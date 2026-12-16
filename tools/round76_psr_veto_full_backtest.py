#!/usr/bin/env python3
"""第 76 輪：否決紅線「PSR 超過五年高點 20%」重測（全部上市股票＋進場股票，隔天收盤進場）。
擁有者 2026-12-16 08:36「都跑」（網站主評級修正方案 T6：比較被紅線剔除與放行兩組）。規則在看結果前寫定（REGISTERED_AT）。

為什麼重測：第 52 輪（2026-11-28）只看「符合進場三條件」的股票、評估日當天收盤進場，結果兩段不一致。
網站的紅線不只用在進場股票，而且新回測統一改成 t 日訊號、t+1 日收盤進場（第 57～66 輪審查）。
注意：本輪是在看過第 52 輪結果之後設計的，期間也大部分重疊，不算獨立的新證據。

用法：python3 -I tools/round76_psr_veto_full_backtest.py <股價資料夾> <營收 revenue.csv.gz> <股本資料夾> <輸出資料夾>

一、資料（只做上市：發行股數只有證交所 MI_QFIIS，2012-05 起每月一份；上櫃沒有歷史股數）
- 市值＝收盤 × 發行股數（評估日當天或之前最近一份）。
- 近 12 個月營收＝評估日已公布的最近 12 個月營收合計（M 月營收在 M＋1 月 11 日起才算公布）；12 個月要連續、都有。
- PSR＝市值 ÷ 近 12 個月營收。五年高點：每月最後一個交易日記一次 PSR，評估日以前 60 個月的最高值，至少要有 48 個月。
- 否決＝PSR > 五年高點 × 1.2（同網站現行紅線；網站的五年高點來自人工核驗紀錄，這裡用月底 PSR 代替）。

二、樣本與報酬
- 評估日：每 5 個交易日，2017-05 起（要先累積 48 個月 PSR）。合格：收盤 ≥ 10 元、前 20 日平均成交金額 ≥ 1,000 萬元。
- t 日收盤後算訊號，t+1 日收盤進場；之後 20、60 個交易日還原報酬。中途下市的股票算到最後一個交易日，不剔除。
  持有期還沒走完的評估日不列入。
- 超額＝減去同一天全部合格上市＋上櫃股票（同樣 t+1 進場）的平均。
- 樣本 A（主要）：全部合格上市股票。樣本 B（附帶）：其中符合進場三條件的（同第 48、52 輪）。
- 分兩段：2017-05～2021、2022～最後。

三、比較方式
- 否決組 − 放行組的超額差，同月配對（每月各自平均後相減，再對月份平均）。
- 另列（只列數字）：之後 60 日跌 20% 以上的比例、60 日報酬最差 5%。

四、事先寫定的判斷（只看樣本 A；每段否決組至少 300 筆、配對月份至少 12 個，否則「樣本不足」）
- 兩段都「60 日差 ≤ −1.0 個百分點，而且 20 日差 ≤ 0」→ 紅線有用：建議網站保留。
- 兩段都「60 日差 ≥ 0」→ 紅線誤殺：建議網站拿掉這條否決，改成只顯示。
- 其他 → 不一致：紅線沒有證據；建議網站改成只顯示、標明未經回測證實，不再當否決。
- 樣本 B 只當參考，不改判斷。結果只寫進 gate-probe；網站規則要擁有者看過、同意後才改。
"""
import bisect
import datetime as dt
import json
import math
import statistics
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from round33_backtest import revenue_index  # noqa: E402
from round45_trust_ratio_backtest import load_shares  # noqa: E402
from round52_psr_veto_backtest import load_revenue_amounts, ttm_revenue  # noqa: E402
from stock_signal_backtest import load, signals  # noqa: E402

REGISTERED_AT = "2026-12-16 08:45 台北"
D = dt.date
START = D(2017, 5, 1)
SPLIT = D(2022, 1, 1)
HORIZONS = (20, 60)


def entry_ok(i, d, score, tech, rv, rvd, ma):
    j = bisect.bisect_right(rvd, d) - 1
    return bool(tech[i] == 0 and score[i] >= 3 and j >= 0 and (d - rv[j][0]).days <= 75 and rv[j][1] > 10
                and ma(5, i) > ma(20, i) and ma(10, i) > ma(20, i) and ma(5, i) > ma(120, i) and ma(10, i) > ma(120, i))


def main(price_folder, revenue_path, shares_folder, out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    series, _ = load(price_folder)
    rev = revenue_index(revenue_path)
    amounts = load_revenue_amounts(revenue_path)
    shares = load_shares(shares_folder)
    cal = sorted({d for rows in series.values() for d, *_ in rows})
    pos = {d: k for k, d in enumerate(cal)}
    eval_days = set(cal[::5])
    last_ok = len(cal) - 1 - (max(HORIZONS) + 1)
    recs = []  # (d, market, entry, veto, ex20raw, ex60raw)
    for (market, code), rows in series.items():
        if len(rows) < 130:
            continue
        dates, close, adj, score, tech, rsi, val20 = signals(rows)
        n = len(rows)
        cs = np.concatenate([[0.0], np.cumsum(adj)])
        ma = lambda k, i: (cs[i + 1] - cs[i + 1 - k]) / k  # noqa: E731
        rv = rev.get((market, code), [])
        rvd = [x[0] for x in rv]
        is_twse = market == "twse"
        sx = shares.get(code) if is_twse else None
        sdates = [x[0] for x in sx] if sx else []
        months = amounts.get(code, {}) if is_twse else {}
        psr_hist = []
        for i in range(120, n - 1):
            d = dates[i]
            psr = None
            if sx and months:
                k = bisect.bisect_right(sdates, d) - 1
                ttm = ttm_revenue(months, d) if k >= 0 else None
                if ttm:
                    psr = close[i] * sx[k][1] / (ttm * 1000)
            if psr is not None and (i + 1 == n or dates[i + 1].month != d.month):
                psr_hist.append((d, psr))
            if d not in eval_days or d < START or pos[d] > last_ok:
                continue
            if close[i] < 10 or val20[i] < 1e7 or math.isnan(score[i]) or math.isnan(tech[i]):
                continue
            rets = {}
            for h in HORIZONS:
                e = min(i + 1 + h, n - 1)  # 下市就算到最後一個交易日
                rets[h] = adj[e] / adj[i + 1] - 1
            veto = None
            if is_twse and psr is not None:
                prior = [p for (pd_, p) in psr_hist if pd_ < d][-60:]
                if len(prior) >= 48:
                    veto = bool(psr > 1.2 * max(prior))
            recs.append((d, market, entry_ok(i, d, score, tech, rv, rvd, ma), veto, rets[20], rets[60]))

    by_day = defaultdict(list)
    for r in recs:
        by_day[r[0]].append(r)
    mean = {h: {d: statistics.fmean(x[4 if h == 20 else 5] for x in v) for d, v in by_day.items()} for h in HORIZONS}
    col = {20: 4, 60: 5}

    def ex(r, h):
        return r[col[h]] - mean[h][r[0]]

    def paired(a, b, h):
        ma_, mb = defaultdict(list), defaultdict(list)
        for r in a:
            ma_[r[0].isoformat()[:7]].append(ex(r, h))
        for r in b:
            mb[r[0].isoformat()[:7]].append(ex(r, h))
        ds = [statistics.fmean(ma_[m]) - statistics.fmean(mb[m]) for m in ma_ if m in mb]
        if len(ds) < 2:
            return None
        return {"mean": statistics.fmean(ds), "se": statistics.stdev(ds) / math.sqrt(len(ds)) * math.sqrt(h / 20),
                "months": len(ds), "vetoed_worse_share": sum(x < 0 for x in ds) / len(ds)}

    def group(rows):
        if not rows:
            return None
        r60 = sorted(r[5] for r in rows)
        return {"n": len(rows), "ex20": statistics.fmean(ex(r, 20) for r in rows), "ex60": statistics.fmean(ex(r, 60) for r in rows),
                "drop20pct_60d": sum(x <= -0.2 for x in r60) / len(r60), "worst5pct_60d": r60[int(len(r60) * 0.05)]}

    summary = {"registeredAt": REGISTERED_AT, "calendarEnd": cal[-1].isoformat(), "parts": {}}
    checks = {}
    for name, lo, hi in (("2017-2021", START, SPLIT), ("2022-", SPLIT, D(2100, 1, 1))):
        part = {}
        for sample, pick in (("A_all", lambda r: True), ("B_entry", lambda r: r[2])):
            rows = [r for r in recs if r[3] is not None and lo <= r[0] < hi and pick(r)]
            vetoed, kept = [r for r in rows if r[3]], [r for r in rows if not r[3]]
            part[sample] = {"vetoed": group(vetoed), "kept": group(kept), "diff20": paired(vetoed, kept, 20), "diff60": paired(vetoed, kept, 60),
                            "vetoed_share": len(vetoed) / len(rows) if rows else None}
        summary["parts"][name] = part
        a = part["A_all"]
        nv = a["vetoed"]["n"] if a["vetoed"] else 0
        if nv < 300 or a["diff60"] is None or a["diff60"]["months"] < 12:
            checks[name] = {"result": "insufficient", "vetoed": nv}
        else:
            d20, d60 = a["diff20"]["mean"], a["diff60"]["mean"]
            checks[name] = {"diff20": d20, "diff60": d60, "vetoed": nv,
                            "result": "useful" if d60 <= -0.01 and d20 <= 0 else "harmful" if d60 >= 0 else "mixed"}
    results = [c["result"] for c in checks.values()]
    summary["checks"] = checks
    summary["decision"] = ("insufficient_sample" if "insufficient" in results else "veto_useful" if all(x == "useful" for x in results)
                           else "veto_harmful" if all(x == "harmful" for x in results) else "inconsistent")
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"decision": summary["decision"], "checks": checks}, ensure_ascii=False))


if __name__ == "__main__":
    main(*sys.argv[1:5])
