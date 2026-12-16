#!/usr/bin/env python3
"""第 79 輪：進場乖離上限（8%、10%、12%）重測，改成隔天收盤進場、照 11/27 檢討原文的判斷標準。
擁有者 2026-12-16 23:22「好.都做」（網站主評級修正方案 T3＝11/27 檢討第三節題目 1）。規則在看結果前寫定（REGISTERED_AT）。

不是獨立證據（寫規則前就知道）：第 50 輪（2026-11-28，同一批股價、當天收盤進場）已測過同一組上限，結果不支持
（大虧比例降、每筆平均少 0.35～0.57 個百分點），而且當時算出的「20 日內跌 20%」比例是 4.2%／5.5%，不是檢討文寫的約 8%。
這輪只改兩件事：①訊號日 t、t+1 收盤進場；出場也是跌破 20 日線那天的下一個交易日收盤賣（股價資料只有收盤，沒有開盤，
檢討原文寫 t+1 開盤，這裡用 t+1 收盤，同第 63 輪）。②判斷標準改用檢討原文的兩條。

用法：python3 -I tools/round79_entry_bias_cap_t1_backtest.py <股價資料夾> <營收 revenue.csv.gz> <輸出資料夾>

一、進場（同第 50 輪）
- 每 5 個交易日檢查；合格（121 筆以上歷史、收盤 ≥ 10、前 20 日均額 ≥ 1,000 萬）且符合網站進場三條件（同第 48、50 輪）。
- 乖離＝訊號日收盤 ÷ 20 日線 − 1（還原價）。基準＝全部買；比較＝乖離 ≤ 8%、≤ 10%、≤ 12% 才買。
- t+1 收盤買。同一檔持有中不重複進場。出場：收盤跌破 20 日線那天的下一個交易日收盤賣，最長持有 60 個交易日；
  股票中途下市就算到最後一天。每筆扣一買一賣 0.585%。還原價。分 2006–2015、2016–最後（依訊號日）。
  訊號日在資料最後一天前 95 個日曆日內的不列入（同第 50 輪，避免持有期間不完整）。

二、指標
- crash20：進場後 20 個交易日內（不含進場日）最低收盤 ÷ 進場價 − 1 ≤ −20% 的比例。
- ex20、ex60：進場價起固定持有 20、60 個交易日的報酬，減去同期間所有合格股票等權指數（合格看前一天）的報酬；
  中途下市算到最後一天，不剔除。對每筆交易平均。
- 另列（只列數字）：每筆平均（跌破 20 日線出場、扣成本）、中位數、最差 5%、虧損 > 10% 比例、每筆報酬平均 ÷ 標準差。

三、事先寫定的判斷（照 11/27 檢討第三節題目 1，兩段都要成立）
- 對每個上限 X 各自判斷：① 上限組 crash20 ≤ 4.5%；② 上限組 ex20 ≥ 基準 ex20，而且 ex60 ≥ 基準 ex60。
- 檢討原文另寫「或夏普值／卡瑪比率明顯提升」可替代②，但沒有定義多少算明顯，這輪不採用，只列數字。
- 三個上限都不通過 → 不支持加乖離上限。有通過的 → 列出哪幾個；三個一起試，有多重比較的問題，要註明。
- 結果只寫進 gate-probe；網站規則要擁有者看過、同意後才改。
"""
import datetime as dt
import json
import math
import statistics
import sys
from bisect import bisect_right
from collections import defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from round33_backtest import revenue_index  # noqa: E402
from stock_signal_backtest import load, signals  # noqa: E402

REGISTERED_AT = "2026-12-16 23:35 台北"
D = dt.date
COST = 0.00585
SPLIT = D(2016, 1, 1)
CAPS = {"all": None, "cap8": 0.08, "cap10": 0.10, "cap12": 0.12}


def simulate(adj, ma, entries, n, cap, market_ret):
    trades, free_from = [], -1
    for i, bias in entries:
        e = i + 1
        if e >= n or i <= free_from or (cap is not None and bias > cap):
            continue
        exit_i = None
        for k in range(e + 1, min(e + 60, n - 1) + 1):
            if adj[k] < ma(20, k):
                exit_i = min(k + 1, n - 1)
                break
        if exit_i is None:
            exit_i = min(e + 60, n - 1)
        low20 = adj[e + 1:min(e + 21, n)].min() / adj[e] - 1 if e + 1 < n else 0.0
        ex = {}
        for h in (20, 60):
            end = min(e + h, n - 1)
            ex[h] = float(adj[end] / adj[e] - 1) - market_ret(e, h)
        trades.append((i, adj[exit_i] / adj[e] - 1 - COST, exit_i - e, low20, ex[20], ex[60]))
        free_from = exit_i
    return trades


def report(rows):
    if not rows:
        return None
    rets = np.array([t[1] for t in rows])
    return {"n": len(rows), "mean": float(rets.mean()), "median": float(np.median(rets)), "p5": float(np.percentile(rets, 5)),
            "loss10": float((rets < -0.10).mean()), "days": float(np.mean([t[2] for t in rows])),
            "mean_over_sd": float(rets.mean() / rets.std()) if rets.std() > 0 else None,
            "crash20": float(np.mean([t[3] <= -0.20 for t in rows])),
            "ex20": float(np.mean([t[4] for t in rows])), "ex60": float(np.mean([t[5] for t in rows]))}


def main(price_folder, revenue_path, out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    series, _ = load(price_folder)
    rev = revenue_index(revenue_path)
    cal = sorted({d for rows in series.values() for d, *_ in rows})
    eval_days = set(cal[::5])
    prepared, daily = [], defaultdict(list)
    for (market, code), rows in series.items():
        if len(rows) < 130:
            continue
        dates, close, adj, score, tech, rsi, val20 = signals(rows)
        ok = (close >= 10) & (val20 >= 1e7)
        for i in range(1, len(rows)):
            if ok[i - 1] and rows[i][2] is not None:
                daily[dates[i]].append(rows[i][2])
        prepared.append((market, code, dates, close, adj, score, tech, val20))
    mdates = sorted(daily)
    mpos = {d: k for k, d in enumerate(mdates)}
    mlevel = np.cumprod([1 + statistics.fmean(daily[d]) for d in mdates])
    trades = {k: [] for k in CAPS}
    for market, code, dates, close, adj, score, tech, val20 in prepared:
        n = len(dates)
        cs = np.concatenate([[0.0], np.cumsum(adj)])
        ma = lambda k, i, cs=cs: (cs[i + 1] - cs[i + 1 - k]) / k  # noqa: E731

        def market_ret(e, h, dates=dates, n=n):
            # 個股下市（或資料結束）前就停在最後一天，指數用同樣的起訖日
            end = min(e + h, n - 1)
            a, b = mpos.get(dates[e]), mpos.get(dates[end])
            if a is None or b is None:
                return 0.0
            return float(mlevel[b] / mlevel[a] - 1)
        rv = rev.get((market, code), [])
        rvd = [x[0] for x in rv]
        entries = []
        for i in range(120, n - 1):
            d = dates[i]
            if d not in eval_days or d > cal[-1] - dt.timedelta(days=95):
                continue
            if close[i] < 10 or val20[i] < 1e7 or math.isnan(score[i]) or math.isnan(tech[i]):
                continue
            m5, m10, m20, m120 = ma(5, i), ma(10, i), ma(20, i), ma(120, i)
            j = bisect_right(rvd, d) - 1
            if (tech[i] == 0 and score[i] >= 3 and j >= 0 and (d - rv[j][0]).days <= 75 and rv[j][1] > 10
                    and m5 > m20 and m10 > m20 and m5 > m120 and m10 > m120):
                entries.append((i, adj[i] / m20 - 1))
        for name, cap in CAPS.items():
            trades[name].extend((dates[t[0]],) + t[1:] for t in simulate(adj, ma, entries, n, cap, market_ret))
    summary = {"registeredAt": REGISTERED_AT, "last_day": cal[-1].isoformat(), "parts": {}}
    for pname, pf in (("2006-2015", lambda d: d < SPLIT), ("2016-", lambda d: d >= SPLIT), ("all", lambda d: True)):
        summary["parts"][pname] = {k: report([t for t in v if pf(t[0])]) for k, v in trades.items()}
    checks = {}
    for cap in ("cap8", "cap10", "cap12"):
        checks[cap] = {}
        for pname in ("2006-2015", "2016-"):
            a, c = summary["parts"][pname]["all"], summary["parts"][pname][cap]
            checks[cap][pname] = {"crash20": c["crash20"], "crash20_base": a["crash20"], "ex20_diff": c["ex20"] - a["ex20"],
                                  "ex60_diff": c["ex60"] - a["ex60"], "mean_diff": c["mean"] - a["mean"],
                                  "pass": c["crash20"] <= 0.045 and c["ex20"] >= a["ex20"] and c["ex60"] >= a["ex60"]}
    summary["checks"] = checks
    passed = [k for k, v in checks.items() if all(x["pass"] for x in v.values())]
    summary["decision"] = {"passed_caps": passed, "result": "supported_for_" + "_".join(passed) if passed else "not_supported"}
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"decision": summary["decision"], "checks": checks}, ensure_ascii=False))


if __name__ == "__main__":
    main(*sys.argv[1:4])
