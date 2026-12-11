#!/usr/bin/env python3
"""第 73 輪：三級趨勢評級「A 進場／N 中性／D 避開」是否由高到低排好、而且在各段各市場都穩。
擁有者 2026-12-12 04:56 台北回「1」（第 72 輪後選「先回測三級版本」）。規則在看結果前寫定並 commit、push（REGISTERED_AT）。只回測，不改網站。

**先說清楚的限制**：三級的想法是看過第 49、72 輪結果才提出的（同一批資料上 B、C 分不出來）。所以本輪就算通過，
也只是「事後合併在同一批歷史資料上站得住、而且不靠少數年份或單一市場」，不是全新的樣本外證據。
真正樣本外要靠 2026-12-12 以後的資料（另行追蹤）。

用法：python3 -I tools/round73_three_tier_backtest.py <股價資料夾> <營收 revenue.csv.gz> <輸出資料夾>

一、樣本、進場、報酬：完全同第 72 輪（每 5 個交易日、上市＋上櫃、還原價、收盤 ≥ 10、20 日均額 ≥ 1,000 萬、
    至少 121 筆歷史；t 判斷、t+1 收盤進場；20／60／120 日；下市算到最後一筆；只依市場日曆排除最後幾天；
    超額＝減同一天全部合格股票平均；先月平均再平均）。
二、分級（依序）：D＝收盤 < 20 日線且 < 60 日線；A＝收盤 ≥ 20 日線且進場三條件（同第 72 輪）；N＝其餘
    （第 72 輪的 B、C 合併：收盤在 20 日線上未達進場、或只跌破 20 日線仍在 60 日線上）。
三、事先寫定的判斷（全部都要通過才算支持）
1. 排序：2006–2015、2016– 兩段，20、60、120 日超額都嚴格 A > N > D。
2. 幅度：兩段 60 日 A − N（同月配對）≥ +1.0 個百分點，N − D ≥ +0.5 個百分點。
3. 不靠單一時段或市場：2006–2013、2014–2018、2019– 三段，以及上市、上櫃分開（各分 2006–2015、2016– 兩段），
   60 日都嚴格 A > N > D。
4. 不靠少數年份：每個日曆年各算一次 60 日排序，2006–2015、2016– 兩段裡各至少 70% 的年份 A > N > D
   （最後一個日曆年若評估日不足 6 個月就不算）。
5. 只列數字：各級占比、60 日最差 5%（原始報酬）、A − D。
結果只寫進 gate-probe（第 72 輪同一分支）；網站規則要擁有者看過、同意後才改。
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
from round48_entry_gross_margin_backtest import month_stats  # noqa: E402
from stock_signal_backtest import load, signals  # noqa: E402

REGISTERED_AT = "2026-12-12 05:00 台北"
D = dt.date
HORIZONS = (20, 60, 120)
TIERS = ("A", "N", "D")
MAIN = (("2006-2015", D(2006, 1, 1), D(2016, 1, 1)), ("2016-", D(2016, 1, 1), D(2100, 1, 1)))
SUB = (("2006-2013", D(2006, 1, 1), D(2014, 1, 1)), ("2014-2018", D(2014, 1, 1), D(2019, 1, 1)), ("2019-", D(2019, 1, 1), D(2100, 1, 1)))


def main(price_folder, revenue_path, out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    series, _ = load(price_folder)
    rev = revenue_index(revenue_path)
    cal = sorted({d for rows in series.values() for d, *_ in rows})
    cal_pos = {d: k for k, d in enumerate(cal)}
    eval_days = set(cal[::5])
    last = len(cal) - 1
    recs = []  # (date, market, tier, {h: ret})
    for (market, code), rows in series.items():
        if len(rows) < 130:
            continue
        dates, close, adj, score, tech, rsi, val20 = signals(rows)
        n = len(rows)
        cs = np.concatenate([[0.0], np.cumsum(adj)])
        ma = lambda k, i: (cs[i + 1] - cs[i + 1 - k]) / k  # noqa: E731
        rv = rev.get((market, code), [])
        rvd = [x[0] for x in rv]
        for i in range(120, n - 1):
            d = dates[i]
            if d not in eval_days:
                continue
            if close[i] < 10 or val20[i] < 1e7 or math.isnan(score[i]) or math.isnan(tech[i]):
                continue
            m5, m10, m20, m60, m120 = ma(5, i), ma(10, i), ma(20, i), ma(60, i), ma(120, i)
            c = adj[i]
            j = bisect_right(rvd, d) - 1
            entry = (tech[i] == 0 and score[i] >= 3 and j >= 0 and (d - rv[j][0]).days <= 75 and rv[j][1] > 10
                     and m5 > m20 and m10 > m20 and m5 > m120 and m10 > m120)
            tier = "D" if c < m20 and c < m60 else "A" if (c >= m20 and entry) else "N"
            p = cal_pos[d]
            ret = {h: (adj[min(i + 1 + h, n - 1)] / adj[i + 1] - 1) if p + 1 + h <= last else None for h in HORIZONS}
            recs.append((d, market, tier, ret))

    day_mean = {h: {} for h in HORIZONS}
    by_day = defaultdict(list)
    for r in recs:
        by_day[r[0]].append(r[3])
    for d, v in by_day.items():
        for h in HORIZONS:
            xs = [x[h] for x in v if x[h] is not None]
            if xs:
                day_mean[h][d] = statistics.fmean(xs)

    def ex(r, h):
        return None if r[3][h] is None or r[0] not in day_mean[h] else r[3][h] - day_mean[h][r[0]]

    def stats(rows, h):
        return month_stats([(r[0].isoformat()[:7], e) for r in rows if (e := ex(r, h)) is not None], h)

    def paired(a, b, h):
        ma_, mb = defaultdict(list), defaultdict(list)
        for rows, m in ((a, ma_), (b, mb)):
            for r in rows:
                e = ex(r, h)
                if e is not None:
                    m[r[0].isoformat()[:7]].append(e)
        ds = [statistics.fmean(ma_[k]) - statistics.fmean(mb[k]) for k in ma_ if k in mb]
        if len(ds) < 2:
            return None
        return {"mean": statistics.fmean(ds), "se": statistics.stdev(ds) / math.sqrt(len(ds)) * math.sqrt(h / 20), "months": len(ds)}

    def block(rows):
        g = {t: [r for r in rows if r[2] == t] for t in TIERS}
        res = {t: {"n": len(v), "share": len(v) / len(rows) if rows else None, **{f"ex{h}": stats(v, h) for h in HORIZONS}} for t, v in g.items()}
        for h in HORIZONS:
            m = [res[t][f"ex{h}"]["mean"] if res[t][f"ex{h}"] else None for t in TIERS]
            res[f"order{h}"] = None not in m and m[0] > m[1] > m[2]
        return res, g

    def worst5(rows):
        xs = sorted(r[3][60] for r in rows if r[3][60] is not None)
        return xs[int(len(xs) * 0.05)] if xs else None

    summary = {"registeredAt": REGISTERED_AT, "records": len(recs), "lastDate": cal[-1].isoformat(), "main": {}, "sub": {}, "market": {}, "years": {}, "checks": {}}
    ch = summary["checks"]
    for name, lo, hi in MAIN:
        rows = [r for r in recs if lo <= r[0] < hi]
        res, g = block(rows)
        for t in TIERS:
            res[t]["worst5_60"] = worst5(g[t])
        res["A_minus_N"] = {f"ex{h}": paired(g["A"], g["N"], h) for h in HORIZONS}
        res["N_minus_D"] = {f"ex{h}": paired(g["N"], g["D"], h) for h in HORIZONS}
        res["A_minus_D"] = {f"ex{h}": paired(g["A"], g["D"], h) for h in HORIZONS}
        summary["main"][name] = res
        ch[f"c1_{name}"] = all(res[f"order{h}"] for h in HORIZONS)
        ch[f"c2_{name}"] = res["A_minus_N"]["ex60"]["mean"] >= 0.01 and res["N_minus_D"]["ex60"]["mean"] >= 0.005
        for mk in ("twse", "tpex"):
            r2, _ = block([r for r in rows if r[1] == mk])
            summary["market"][f"{mk}_{name}"] = r2
            ch[f"c3_{mk}_{name}"] = r2["order60"]
        # 年份
        years = sorted({r[0].year for r in rows})
        yr = {}
        for y in years:
            yrows = [r for r in rows if r[0].year == y]
            months = {r[0].month for r in yrows if r[3][60] is not None}
            if len(months) < 6:
                continue
            r3, _ = block(yrows)
            yr[y] = {"order60": r3["order60"], **{t: r3[t]["ex60"]["mean"] if r3[t]["ex60"] else None for t in TIERS}}
        summary["years"][name] = yr
        frac = sum(v["order60"] for v in yr.values()) / len(yr) if yr else 0
        ch[f"c4_{name}_share"] = frac
        ch[f"c4_{name}"] = frac >= 0.7
    for name, lo, hi in SUB:
        r2, _ = block([r for r in recs if lo <= r[0] < hi])
        summary["sub"][name] = r2
        ch[f"c3_{name}"] = r2["order60"]
    passed = all(v for k, v in ch.items() if not k.endswith("_share"))
    summary["decision"] = "supported" if passed else "not_supported"
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    pct = lambda x: None if x is None else round(x * 100, 2)  # noqa: E731
    print(json.dumps({"records": len(recs), "decision": summary["decision"], "checks": ch}, ensure_ascii=False, indent=1))
    for name, *_ in MAIN:
        m = summary["main"][name]
        print(name, {t: (m[t]["n"], round(m[t]["share"], 3), *[pct(m[t][f"ex{h}"]["mean"]) for h in HORIZONS], pct(m[t]["worst5_60"])) for t in TIERS})
        for k in ("A_minus_N", "N_minus_D", "A_minus_D"):
            print(" ", k, {h: (pct(v["mean"]), pct(v["se"])) for h, v in m[k].items()})
        print("  years", {y: (v["order60"], pct(v["A"]), pct(v["N"]), pct(v["D"])) for y, v in summary["years"][name].items()})
    for k, v in list(summary["sub"].items()) + list(summary["market"].items()):
        print(k, {t: pct(v[t]["ex60"]["mean"]) for t in TIERS}, "order60", v["order60"])


if __name__ == "__main__":
    main(*sys.argv[1:4])
