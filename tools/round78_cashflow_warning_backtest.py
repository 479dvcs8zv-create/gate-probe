#!/usr/bin/env python3
"""第 78 輪：現金流警訊（網站財報提示：近三年營業現金流為負、近三年自由現金流為負）之後有沒有比較差。
擁有者 2026-12-16 08:36「都跑」（網站主評級修正方案 T5：現金流警訊分組，之前沒有任何回測）。規則在看結果前寫定（REGISTERED_AT），
寫的時候還沒有歷史現金流資料（要另外抓）。

用法：python3 -I tools/round78_cashflow_warning_backtest.py <t163sb04 原始頁資料夾> <cashflow 資料夾> <股價資料夾> <營收 revenue.csv.gz> <輸出資料夾>

一、資料
- 現金流：FinMind TaiwanStockCashFlowsStatement（網站財報品質卡用的同一個資料集），tools/build_cashflow_dataset.py 抓的
  results/backtest-data/cashflow/cashflow.csv.gz。營業現金流用 CashFlowsFromOperatingActivities（缺才用 NetCashInflowFromOperatingActivities），
  資本支出用 PropertyAndPlantAndEquipment（取得不動產、廠房及設備）。都是年度累計，還原成單季（上一季缺就不算）。
- 淨利：t163sb04 綜合損益表彙總「本期淨利（淨損）」，一般產業格式（同第 47 輪），年度累計還原單季。2013Q1 起。
- 兩份都是現在的版本（含事後更正），須註明。FinMind 沒有的已下市公司就缺，須註明。

二、警訊（照網站現行算法：最近 12 個連續季度）
- W1 營業現金流警訊：12 季淨利合計 > 0，而且 12 季營業現金流合計 < 0（網站「營業現金流／淨利為負」）。
- W2 自由現金流警訊：12 季（營業現金流＋資本支出）合計 < 0（資本支出是負數，同網站）。
- 有警訊＝W1 或 W2。要 12 季營業現金流、資本支出、淨利都齊全才列入（沒有警訊組也一樣）。

三、訊號日、進場與結果（同第 77 輪）
- t＝法定公告期限（Q1 5/15、Q2 8/14、Q3 11/14、年報 3/31）當天或之前最後一個交易日；t+1 收盤進場。
- 合格（看 t 日）：收盤 ≥ 10 元、前 20 日平均成交金額 ≥ 1,000 萬元，上市＋上櫃。
- 之後 20、60 個交易日還原報酬，中途下市算到最後一天；超額＝減去全部合格股票等權指數。每季一批，對批次平均。
- 分兩段：2016–2020、2021–最後（依進場日；12 季要從 2013Q1 累積，2016 起才有）。
- 另列（只列數字）：W1、W2 各自；進場三條件股票裡有警訊 vs 沒警訊。

四、事先寫定的判斷
- 每段有警訊的股票平均每季至少 30 檔，否則「樣本不足」。
- 兩段都「有警訊 − 沒警訊 的 60 日超額差 ≤ −1.0 個百分點，而且 20 日差 < 0」→ 警訊有用：網站保留提示，
  可以考慮放進評級（例如降級），要擁有者同意。
- 否則 → 沒有證據說警訊能分出好壞：網站維持只顯示（修正方案 R5），不放進評級。
- 結果只寫進 gate-probe；網站要擁有者同意才改。
"""
import bisect
import csv
import datetime as dt
import gzip
import json
import math
import re
import statistics
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from round33_backtest import revenue_index  # noqa: E402
from round47_gross_margin_backtest import cells, num  # noqa: E402
from stock_signal_backtest import load, signals  # noqa: E402

REGISTERED_AT = "2026-12-16 08:45 台北"
SPLIT = "2021-01-01"
START = "2016-01-01"
HORIZONS = (20, 60)
DEADLINE = {1: (5, 15), 2: (8, 14), 3: (11, 14), 4: (3, 31)}
CFO_MAIN, CFO_ALT, CAPEX = "CashFlowsFromOperatingActivities", "NetCashInflowFromOperatingActivities", "PropertyAndPlantAndEquipment"


def parse_net_income(body):
    text = body.decode("utf-8", "replace")
    out = {}
    for table in re.findall(r"<table[^>]*>(.*?)</table>", text, re.S | re.I):
        rows = re.findall(r"<tr[^>]*>(.*?)</tr>", table, re.S | re.I)
        if not rows:
            continue
        head = cells(rows[0])
        if "公司代號" not in head or "營業收入" not in head or "本期淨利（淨損）" not in head:
            continue
        if "營業毛利（毛損）淨額" not in head and "營業毛利（毛損）" not in head:
            continue
        ic, ni = head.index("公司代號"), head.index("本期淨利（淨損）")
        for row in rows[1:]:
            c = cells(row)
            if len(c) <= ni or not re.fullmatch(r"[1-9]\d{3}", c[ic]):
                continue
            v = num(c[ni])
            if v is not None:
                out[c[ic]] = v
    return out


def single_quarters(cum):
    """cum: {(年, 季): 累計值} → {(年, 季): 單季值}"""
    out = {}
    for (y, s), v in cum.items():
        if s == 1:
            out[(y, s)] = v
        elif (y, s - 1) in cum:
            out[(y, s)] = v - cum[(y, s - 1)]
    return out


def load_net_income(raw):
    cum = defaultdict(dict)  # code -> (y, s) -> 累計
    for p in sorted(Path(raw).glob("*-*-*.html.gz")):
        m, y, s = p.name[:-len(".html.gz")].split("-")
        year, season = int(y) + 1911, int(s)
        if (year, season) >= (2026, 3):
            continue
        with gzip.open(p, "rb") as f:
            for code, v in parse_net_income(f.read()).items():
                cum[code][(year, season)] = v
    return {code: single_quarters(c) for code, c in cum.items()}


def load_cashflow(folder):
    raw = defaultdict(lambda: defaultdict(dict))  # code -> type -> (y, s) -> 累計
    with gzip.open(Path(folder) / "cashflow.csv.gz", "rt", newline="") as f:
        for r in csv.DictReader(f):
            d = dt.date.fromisoformat(r["date"])
            if (d.month, d.day) not in ((3, 31), (6, 30), (9, 30), (12, 31)):
                continue
            raw[r["code"]][r["type"]][(d.year, (d.month - 1) // 3 + 1)] = float(r["value"])
    out = {}
    for code, types in raw.items():
        cfo_cum = dict(types.get(CFO_ALT, {}))
        cfo_cum.update(types.get(CFO_MAIN, {}))
        out[code] = (single_quarters(cfo_cum), single_quarters(types.get(CAPEX, {})))
    return out


def last12(y, s):
    keys = []
    for _ in range(12):
        keys.append((y, s))
        y, s = (y, s - 1) if s > 1 else (y - 1, 4)
    return keys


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
            if not all(q in cfo and q in capex for q in keys):
                continue
            market, dates, index, adj, score, tech, ok = prepared[code]
            t, e = index.get(t_day), index.get(e_day)
            if t is None or e is None or not ok[t]:
                continue
            ni12, cfo12, fcf12 = sum(nq[q] for q in keys), sum(cfo[q] for q in keys), sum(cfo[q] + capex[q] for q in keys)
            w1, w2 = ni12 > 0 and cfo12 < 0, fcf12 < 0
            rec = {}
            for h in HORIZONS:
                end = min(e + h, len(dates) - 1)
                rec[h] = float(adj[end] / adj[e] - 1) - (mlevel[mpos[e_day] + h] / mlevel[mpos[e_day]] - 1)
            groups["warn" if w1 or w2 else "clear"].append(rec)
            if w1:
                groups["W1"].append(rec)
            if w2:
                groups["W2"].append(rec)
            if entry_ok(code, t):
                groups["entry_warn" if w1 or w2 else "entry_clear"].append(rec)
        batch = {"quarter": f"{year}Q{season}", "signal": t_day.isoformat(), "entry": e_day.isoformat(), "n": {g: len(v) for g, v in groups.items()}}
        for h in HORIZONS:
            for g, v in groups.items():
                batch[f"{g}_ex{h}"] = statistics.fmean(x[h] for x in v) if v else None
            for a, b in (("warn", "clear"), ("W1", "clear"), ("W2", "clear"), ("entry_warn", "entry_clear")):
                if batch.get(f"{a}_ex{h}") is not None and batch.get(f"{b}_ex{h}") is not None:
                    batch[f"{a}_minus_{b}_{h}"] = batch[f"{a}_ex{h}"] - batch[f"{b}_ex{h}"]
        if batch["n"].get("warn") or batch["n"].get("clear"):
            batches.append(batch)

    def agg(rows, key):
        xs = [b[key] for b in rows if b.get(key) is not None]
        if not xs:
            return None
        return {"mean": statistics.fmean(xs), "se": statistics.stdev(xs) / math.sqrt(len(xs)) if len(xs) > 1 else None,
                "batches": len(xs), "positive": sum(x > 0 for x in xs) / len(xs)}

    parts = {"2016-2020": [b for b in batches if START <= b["entry"] < SPLIT], "2021-": [b for b in batches if b["entry"] >= SPLIT]}
    keys = [f"{g}_ex{h}" for g in ("warn", "clear", "W1", "W2", "entry_warn", "entry_clear") for h in HORIZONS]
    keys += [f"{a}_minus_{b}_{h}" for a, b in (("warn", "clear"), ("W1", "clear"), ("W2", "clear"), ("entry_warn", "entry_clear")) for h in HORIZONS]
    summary = {"registeredAt": REGISTERED_AT, "batches": len(batches), "parts": {}}
    checks = {}
    for name, rows in parts.items():
        p = {key: agg(rows, key) for key in keys}
        p["avg_counts"] = {g: statistics.fmean(b["n"].get(g, 0) for b in rows) for g in ("warn", "clear", "W1", "W2", "entry_warn", "entry_clear")} if rows else None
        summary["parts"][name] = p
        if not rows or p["avg_counts"]["warn"] < 30:
            checks[name] = {"result": "insufficient", "avg_warn": p["avg_counts"]["warn"] if rows else 0}
            continue
        d20, d60 = (p["warn_minus_clear_20"] or {}).get("mean"), (p["warn_minus_clear_60"] or {}).get("mean")
        checks[name] = {"diff20": d20, "diff60": d60, "result": "useful" if d60 is not None and d20 is not None and d60 <= -0.01 and d20 < 0 else "not_useful"}
    summary["checks"] = checks
    res = [c["result"] for c in checks.values()]
    summary["decision"] = "insufficient_sample" if "insufficient" in res else "warning_useful" if all(r == "useful" for r in res) else "not_supported"
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "batches.json").write_text(json.dumps(batches, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"batches": len(batches), "decision": summary["decision"], "checks": checks}, ensure_ascii=False))


if __name__ == "__main__":
    main(*sys.argv[1:6])
