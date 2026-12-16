#!/usr/bin/env python3
"""第 77 輪事後補做（看過結果才加，不改判斷）：在符合進場三條件的股票裡，雙增 DD 與不是 DD 的 20／60 日超額差。
同第 48 輪的問法（毛利率疊在進場條件上 2019 後沒加分）。其餘定義全部同 round77_margin_double_rise_backtest.py。
用法同第 77 輪主程式，輸出 posthoc_entry.json。"""
import bisect, json, math, statistics, sys
from collections import defaultdict
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).parent))
from round33_backtest import revenue_index  # noqa: E402
from round77_margin_double_rise_backtest import quarterly, deadline, HORIZONS, SPLIT  # noqa: E402
from stock_signal_backtest import load, signals  # noqa: E402


def main(raw, price_folder, revenue_path, out_folder):
    q = quarterly(raw)
    series, _ = load(price_folder)
    rev = revenue_index(revenue_path)
    daily, prepared = defaultdict(list), {}
    for (market, code), rows in series.items():
        if len(rows) < 200:
            continue
        dates, close, adj, score, tech, rsi, val20 = signals(rows)
        ok = (close >= 10) & (val20 >= 1e7)
        prepared[code] = (market, dates, {d: i for i, d in enumerate(dates)}, adj, score, tech, ok)
        for i in range(1, len(rows)):
            if ok[i - 1] and rows[i][2] is not None:
                daily[dates[i]].append(rows[i][2])
    mdates = sorted(daily); mpos = {d: k for k, d in enumerate(mdates)}
    mlevel = np.cumprod([1 + statistics.fmean(daily[d]) for d in mdates])

    def entry_ok(code, i):
        market, dates, _, adj, score, tech, ok = prepared[code]
        if i < 120 or math.isnan(score[i]) or math.isnan(tech[i]):
            return False
        cs = np.cumsum(adj[i - 119:i + 1]); ma = lambda k: (cs[-1] - (cs[-1 - k] if k < 120 else 0.0)) / k  # noqa: E731
        rv = rev.get((market, code), []); j = bisect.bisect_right([x[0] for x in rv], dates[i]) - 1
        return bool(tech[i] == 0 and score[i] >= 3 and j >= 0 and (dates[i] - rv[j][0]).days <= 75 and rv[j][1] > 10
                    and ma(5) > ma(20) and ma(10) > ma(20) and ma(5) > ma(120) and ma(10) > ma(120))
    batches = []
    for (year, season) in sorted(q):
        prev_q = (year, season - 1) if season > 1 else (year - 1, 4)
        if prev_q not in q or (year - 1, season) not in q:
            continue
        k = bisect.bisect_right(mdates, deadline(year, season)) - 1
        if k < 0 or k + 1 + max(HORIZONS) >= len(mdates):
            continue
        t_day, e_day = mdates[k], mdates[k + 1]
        g = defaultdict(list)
        for code, (gm, om) in q[(year, season)].items():
            a, b = q[prev_q].get(code), q[(year - 1, season)].get(code)
            if a is None or b is None or code not in prepared:
                continue
            market, dates, index, adj, score, tech, ok = prepared[code]
            t, e = index.get(t_day), index.get(e_day)
            if t is None or e is None or not ok[t] or not entry_ok(code, t):
                continue
            dd = gm > a[0] and gm > b[0] and om > a[1] and om > b[1]
            g["dd" if dd else "not"].append({h: float(adj[min(e + h, len(dates) - 1)] / adj[e] - 1) - (mlevel[mpos[e_day] + h] / mlevel[mpos[e_day]] - 1) for h in HORIZONS})
        if g["dd"] and g["not"]:
            batches.append({"entry": e_day.isoformat(), "n_dd": len(g["dd"]), "n_not": len(g["not"]),
                            **{f"diff{h}": statistics.fmean(x[h] for x in g["dd"]) - statistics.fmean(x[h] for x in g["not"]) for h in HORIZONS}})
    res = {}
    for name, rows in (("2014-2018", [b for b in batches if b["entry"] < SPLIT]), ("2019-", [b for b in batches if b["entry"] >= SPLIT])):
        res[name] = {f"diff{h}": {"mean": statistics.fmean(b[f"diff{h}"] for b in rows), "se": statistics.stdev(b[f"diff{h}"] for b in rows) / math.sqrt(len(rows)), "batches": len(rows)} for h in HORIZONS}
        res[name]["n_dd"] = sum(b["n_dd"] for b in rows); res[name]["n_not"] = sum(b["n_not"] for b in rows)
    Path(out_folder, "posthoc_entry.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False))


if __name__ == "__main__":
    main(*sys.argv[1:5])
