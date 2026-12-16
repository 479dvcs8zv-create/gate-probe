#!/usr/bin/env python3
"""第 82 輪：「有賺錢但營業現金流為負」（12 季淨利合計 > 0、12 季營業現金流合計 < 0）之後是否比較差——事先登記重測。
擁有者 2026-12-16 23:22「好.都做」。假設來自第 78 輪看完結果後拆出的附帶觀察（60 日 −2.22／−2.63 pp，對「沒有任何警訊」的股票）。
規則在看這輪結果前寫定（REGISTERED_AT）。

不是獨立證據（寫規則前就知道）：資料、期間、批次跟第 78 輪完全一樣，主比較跟第 78 輪的附帶觀察高度重疊。
這輪能新增的只有：①換成比較乾淨的對照組；②事先要求在上市／上櫃兩邊、4 季版本也成立。
真正的樣本外檢驗只能等之後的新季度（2026Q3 起），要另外記錄。

用法：python3 -I tools/round82_profit_negative_cfo_backtest.py <t163sb04 原始頁資料夾> <cashflow 資料夾> <股價資料夾> <營收 revenue.csv.gz> <輸出資料夾>

一、資料、訊號日、進場、報酬：全部同第 78 輪（FinMind 現金流、t163sb04 淨利、公告期限日 t、t+1 收盤進場、
  20／60 日還原報酬減全部合格股票等權指數、中途下市算到最後一天、每季一批對批次平均、2016–2020 與 2021–最後兩段）。
二、分組（12 季淨利、營業現金流都齊全才列入；不需要資本支出）
- P−（主組）：12 季淨利合計 > 0，而且 12 季營業現金流合計 < 0。
- P+（對照）：12 季淨利合計 > 0，而且 12 季營業現金流合計 ≥ 0。（第 78 輪的對照是「沒有任何警訊」，混了自由現金流條件，這輪改掉。）
- 4 季版本：同上，但只用最近 4 季（P4−、P4+）。
三、事先寫定的判斷
- 每段 P− 平均每批至少 20 檔，否則「樣本不足」。
- 主條件：兩段都「P− − P+ 的 60 日超額差 ≤ −1.0 個百分點，而且 20 日差 < 0」。
- 穩健條件（第 78 輪沒看過的切法）：① 上市、上櫃分開，各自 2016 以後全部批次的 60 日差平均 < 0；② 4 季版本兩段 60 日差都 < 0。
- 主條件＋兩個穩健條件都成立 → 支持（仍不是獨立證據，網站要用的話建議只當提示、或等新季度確認）。
  主條件成立但穩健條件沒全過 → 不穩定。主條件不成立 → 不支持。
- 另列（只列數字）：P− 對第 78 輪的「沒有警訊」；進場三條件股票裡 P− 對 P+。
- 結果只寫進 gate-probe；網站要擁有者同意才改。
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
from round78_cashflow_warning_backtest import DEADLINE, HORIZONS, SPLIT, START, last12, load_cashflow, load_net_income  # noqa: E402
from stock_signal_backtest import load, signals  # noqa: E402

REGISTERED_AT = "2026-12-16 23:35 台北"
PAIRS = (("Pneg", "Ppos"), ("P4neg", "P4pos"), ("Pneg_twse", "Ppos_twse"), ("Pneg_tpex", "Ppos_tpex"), ("Pneg", "clear78"), ("entry_Pneg", "entry_Ppos"))


def main(raw, cash_folder, price_folder, revenue_path, out_folder):
    out = Path(out_folder)
    out.mkdir(parents=True, exist_ok=True)
    ni = load_net_income(raw)
    cf = load_cashflow(cash_folder)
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
    mdates = sorted(daily)
    mpos = {d: k for k, d in enumerate(mdates)}
    mlevel = np.cumprod([1 + statistics.fmean(daily[d]) for d in mdates])

    def entry_ok(code, i):
        market, dates, _, adj, score, tech, ok = prepared[code]
        if i < 120 or math.isnan(score[i]) or math.isnan(tech[i]):
            return False
        cs = np.cumsum(adj[i - 119:i + 1])
        ma = lambda k: (cs[-1] - (cs[-1 - k] if k < 120 else 0.0)) / k  # noqa: E731
        rv = rev.get((market, code), [])
        j = bisect.bisect_right([x[0] for x in rv], dates[i]) - 1
        return bool(tech[i] == 0 and score[i] >= 3 and j >= 0 and (dates[i] - rv[j][0]).days <= 75 and rv[j][1] > 10
                    and ma(5) > ma(20) and ma(10) > ma(20) and ma(5) > ma(120) and ma(10) > ma(120))

    quarters = sorted({q for c in ni.values() for q in c})
    batches = []
    for (year, season) in quarters:
        m, d = DEADLINE[season]
        dl = dt.date(year + (1 if season == 4 else 0), m, d)
        k = bisect.bisect_right(mdates, dl) - 1
        if k < 0 or k + 1 + max(HORIZONS) >= len(mdates):
            continue
        t_day, e_day = mdates[k], mdates[k + 1]
        keys = last12(year, season)
        groups = defaultdict(list)
        for code, nq in ni.items():
            if code not in cf or code not in prepared or not all(q in nq for q in keys):
                continue
            cfo, capex = cf[code]
            if not all(q in cfo for q in keys):
                continue
            market, dates, index, adj, score, tech, ok = prepared[code]
            t, e = index.get(t_day), index.get(e_day)
            if t is None or e is None or not ok[t]:
                continue
            rec = {}
            for h in HORIZONS:
                end = min(e + h, len(dates) - 1)
                rec[h] = float(adj[end] / adj[e] - 1) - (mlevel[mpos[e_day] + h] / mlevel[mpos[e_day]] - 1)
            ni12, cfo12 = sum(nq[q] for q in keys), sum(cfo[q] for q in keys)
            ni4, cfo4 = sum(nq[q] for q in keys[:4]), sum(cfo[q] for q in keys[:4])
            if ni12 > 0:
                g = "Pneg" if cfo12 < 0 else "Ppos"
                groups[g].append(rec)
                groups[f"{g}_{market}"].append(rec)
                if entry_ok(code, t):
                    groups[f"entry_{g}"].append(rec)
            if ni4 > 0:
                groups["P4neg" if cfo4 < 0 else "P4pos"].append(rec)
            # 第 78 輪「沒有警訊」：12 季資本支出也要齊全
            if all(q in capex for q in keys):
                fcf12 = sum(cfo[q] + capex[q] for q in keys)
                if not (ni12 > 0 and cfo12 < 0) and not fcf12 < 0:
                    groups["clear78"].append(rec)
        batch = {"quarter": f"{year}Q{season}", "signal": t_day.isoformat(), "entry": e_day.isoformat(), "n": {g: len(v) for g, v in groups.items()}}
        for h in HORIZONS:
            for g, v in groups.items():
                batch[f"{g}_ex{h}"] = statistics.fmean(x[h] for x in v) if v else None
            for a, b in PAIRS:
                if batch.get(f"{a}_ex{h}") is not None and batch.get(f"{b}_ex{h}") is not None:
                    batch[f"{a}_minus_{b}_{h}"] = batch[f"{a}_ex{h}"] - batch[f"{b}_ex{h}"]
        if batch["n"]:
            batches.append(batch)

    def agg(rows, key):
        xs = [b[key] for b in rows if b.get(key) is not None]
        if not xs:
            return None
        return {"mean": statistics.fmean(xs), "se": statistics.stdev(xs) / math.sqrt(len(xs)) if len(xs) > 1 else None,
                "batches": len(xs), "positive": sum(x > 0 for x in xs) / len(xs)}

    parts = {"2016-2020": [b for b in batches if START <= b["entry"] < SPLIT], "2021-": [b for b in batches if b["entry"] >= SPLIT],
             "2016-all": [b for b in batches if b["entry"] >= START]}
    names = sorted({g for b in batches for g in b["n"]})
    keys = [f"{g}_ex{h}" for g in names for h in HORIZONS] + [f"{a}_minus_{b}_{h}" for a, b in PAIRS for h in HORIZONS]
    summary = {"registeredAt": REGISTERED_AT, "batches": len(batches), "parts": {}}
    for name, rows in parts.items():
        p = {key: agg(rows, key) for key in keys}
        p["avg_counts"] = {g: statistics.fmean(b["n"].get(g, 0) for b in rows) for g in names} if rows else None
        summary["parts"][name] = p
    mean = lambda part, key: (summary["parts"][part].get(key) or {}).get("mean")  # noqa: E731
    checks = {}
    for name in ("2016-2020", "2021-"):
        cnt = (summary["parts"][name]["avg_counts"] or {}).get("Pneg", 0)
        d20, d60 = mean(name, "Pneg_minus_Ppos_20"), mean(name, "Pneg_minus_Ppos_60")
        checks[name] = {"avg_Pneg": cnt, "diff20": d20, "diff60": d60, "sample_ok": cnt >= 20,
                        "main": d20 is not None and d60 is not None and d60 <= -0.01 and d20 < 0,
                        "four_quarter_diff60": mean(name, "P4neg_minus_P4pos_60")}
    robust = {"twse_diff60_2016": mean("2016-all", "Pneg_twse_minus_Ppos_twse_60"), "tpex_diff60_2016": mean("2016-all", "Pneg_tpex_minus_Ppos_tpex_60")}
    robust["markets_ok"] = all(v is not None and v < 0 for v in (robust["twse_diff60_2016"], robust["tpex_diff60_2016"]))
    robust["four_quarter_ok"] = all(checks[n]["four_quarter_diff60"] is not None and checks[n]["four_quarter_diff60"] < 0 for n in checks)
    summary["checks"], summary["robust"] = checks, robust
    if not all(c["sample_ok"] for c in checks.values()):
        decision = "insufficient_sample"
    elif not all(c["main"] for c in checks.values()):
        decision = "not_supported"
    elif robust["markets_ok"] and robust["four_quarter_ok"]:
        decision = "supported_not_independent"
    else:
        decision = "fragile"
    summary["decision"] = decision
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "batches.json").write_text(json.dumps(batches, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"batches": len(batches), "decision": decision, "checks": checks, "robust": robust}, ensure_ascii=False))


if __name__ == "__main__":
    main(*sys.argv[1:6])
