#!/usr/bin/env python3
"""第 77 輪：單季毛利率與營業利益率「雙增」（都季增且年增）之後有沒有比較強。
擁有者 2026-12-16 08:36「都跑」（網站主評級修正方案 T4：財報申報日毛利率與營益率雙增，
60 日超額需 > +2.0%，且與進場三條件重疊度 < 40%）。規則在看結果前寫定（REGISTERED_AT）。
注意：第 47 輪（毛利率季增且年增，支持）、第 48 輪（疊在進場三條件上，2019 後沒加分）的結果已經看過；
本輪用同一份財報資料、期間重疊，不算獨立證據。

用法：python3 -I tools/round77_margin_double_rise_backtest.py <t163sb04 原始頁資料夾> <股價資料夾> <營收 revenue.csv.gz> <輸出資料夾>

一、資料
- 公開資訊觀測站 t163sb04「綜合損益表彙總」原始頁（results/backtest-data/eps/raw，2013Q1～2026Q2；2026Q3 只有 30 家，不用）。
- 只用一般產業格式表格（同第 47 輪）：營業收入、營業毛利（毛損）淨額（沒有淨額欄才用營業毛利（毛損））、營業利益（損失）。
- 年度累計還原單季（Q2～Q4＝本季累計 − 上一季累計，上一季缺就不算）。單季毛利率＝毛利 ÷ 營收、營益率＝營業利益 ÷ 營收，營收 ≤ 0 不算。
- 彙總表是現在的版本（含事後更正），須註明。

二、訊號日、進場與分組
- t＝法定公告期限（Q1 5/15、Q2 8/14、Q3 11/14、年報 3/31）當天或之前最後一個交易日；所有公司都等期限過了才算知道。
- t+1＝期限之後第一個交易日，收盤進場（和第 47 輪同一天）。合格（看 t 日）：收盤 ≥ 10 元、前 20 日平均成交金額 ≥ 1,000 萬元。上市＋上櫃。
- 雙增 DD：本季毛利率 > 上一季且 > 去年同季，而且本季營益率 > 上一季且 > 去年同季。六個數字都要有。
- 另列：G（只看毛利率季增且年增，同第 47 輪）、六個數字都有但不是 DD 的「其他」。
- 重疊度：DD 股票裡，t 日同時符合進場三條件（同第 48、52 輪）的比例；每段把各季合起來算。

三、結果
- 之後 20、60 個交易日還原報酬；中途下市算到最後一個交易日，不剔除。超額＝減去同期全部合格股票等權指數（同第 47 輪）。
- 每季一批：每批算 DD 平均超額，再對批次平均；標準誤＝批次值標準差 ÷ √批數。
- 分兩段：2014–2018、2019–最後（依進場日；年增要去年資料，2014 起才有）。

四、事先寫定的判斷（照修正方案 T4）
- 兩段都「DD 的 60 日平均超額 > +2.0%」而且「重疊度 < 40%」→ 通過：可以考慮放回評級或當加分標籤（要擁有者同意）。
- 否則不通過：維持修正方案 R5，只當展示標籤。
- DD − 其他、DD − G 的差只列數字，不改判斷。結果只寫進 gate-probe；網站要擁有者同意才改。
"""
import bisect
import datetime as dt
import gzip
import html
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
SPLIT = "2019-01-01"
HORIZONS = (20, 60)
DEADLINE = {1: (5, 15), 2: (8, 14), 3: (11, 14), 4: (3, 31)}


def parse_page(body):
    """{代號: (累計營收, 累計毛利, 累計營業利益)}，只取一般產業格式。"""
    text = body.decode("utf-8", "replace")
    out = {}
    for table in re.findall(r"<table[^>]*>(.*?)</table>", text, re.S | re.I):
        rows = re.findall(r"<tr[^>]*>(.*?)</tr>", table, re.S | re.I)
        if not rows:
            continue
        head = cells(rows[0])
        if "公司代號" not in head or "營業收入" not in head or "營業利益（損失）" not in head:
            continue
        gp = "營業毛利（毛損）淨額" if "營業毛利（毛損）淨額" in head else "營業毛利（毛損）" if "營業毛利（毛損）" in head else None
        if gp is None:
            continue
        ic, ir, ig, io = head.index("公司代號"), head.index("營業收入"), head.index(gp), head.index("營業利益（損失）")
        for row in rows[1:]:
            c = cells(row)
            if len(c) <= max(ir, ig, io) or not re.fullmatch(r"[1-9]\d{3}", c[ic]):
                continue
            v = (num(c[ir]), num(c[ig]), num(c[io]))
            if None not in v:
                out[c[ic]] = v
    return out


def quarterly(raw):
    cum = defaultdict(dict)
    for p in sorted(Path(raw).glob("*-*-*.html.gz")):
        m, y, s = p.name[:-len(".html.gz")].split("-")
        year, season = int(y) + 1911, int(s)
        if (year, season) >= (2026, 3):
            continue
        with gzip.open(p, "rb") as f:
            cum[(year, season)].update(parse_page(f.read()))
    out = defaultdict(dict)  # (年, 季) -> 代號 -> (毛利率, 營益率)
    for (year, season), rows in cum.items():
        for code, (rev, g, op) in rows.items():
            if season > 1:
                prev = cum.get((year, season - 1), {}).get(code)
                if prev is None:
                    continue
                rev, g, op = rev - prev[0], g - prev[1], op - prev[2]
            if rev > 0:
                out[(year, season)][code] = (g / rev, op / rev)
    return out


def deadline(year, season):
    m, d = DEADLINE[season]
    return dt.date(year + (1 if season == 4 else 0), m, d)


def main(raw, price_folder, revenue_path, out_folder):
    out = Path(out_folder)
    out.mkdir(parents=True, exist_ok=True)
    q = quarterly(raw)
    series, _ = load(price_folder)
    rev = revenue_index(revenue_path)
    daily, prepared = defaultdict(list), {}
    for (market, code), rows in series.items():
        if len(rows) < 200:
            continue
        dates, close, adj, score, tech, rsi, val20 = signals(rows)
        ok = (close >= 10) & (val20 >= 1e7)
        prepared[code] = (market, dates, {d: i for i, d in enumerate(dates)}, close, adj, score, tech, val20, ok)
        for i in range(1, len(rows)):
            if ok[i - 1] and rows[i][2] is not None:
                daily[dates[i]].append(rows[i][2])
    mdates = sorted(daily)
    mpos = {d: k for k, d in enumerate(mdates)}
    mlevel = np.cumprod([1 + statistics.fmean(daily[d]) for d in mdates])

    def entry_ok(code, i):
        market, dates, _, close, adj, score, tech, val20, ok = prepared[code]
        if i < 120 or math.isnan(score[i]) or math.isnan(tech[i]):
            return False
        cs = np.cumsum(adj[i - 119:i + 1])
        ma = lambda k: (cs[-1] - (cs[-1 - k] if k < 120 else 0.0)) / k  # noqa: E731
        rv = rev.get((market, code), [])
        j = bisect.bisect_right([x[0] for x in rv], dates[i]) - 1
        return bool(tech[i] == 0 and score[i] >= 3 and j >= 0 and (dates[i] - rv[j][0]).days <= 75 and rv[j][1] > 10
                    and ma(5) > ma(20) and ma(10) > ma(20) and ma(5) > ma(120) and ma(10) > ma(120))

    batches = []
    for (year, season) in sorted(q):
        prev_q = (year, season - 1) if season > 1 else (year - 1, 4)
        if prev_q not in q or (year - 1, season) not in q:
            continue
        dl = deadline(year, season)
        k = bisect.bisect_right(mdates, dl) - 1
        if k < 0 or k + 1 + max(HORIZONS) >= len(mdates):
            continue
        t_day, e_day = mdates[k], mdates[k + 1]
        groups, overlap = defaultdict(list), [0, 0]
        for code, (gm, om) in q[(year, season)].items():
            a, b = q[prev_q].get(code), q[(year - 1, season)].get(code)
            if a is None or b is None or code not in prepared:
                continue
            market, dates, index, close, adj, score, tech, val20, ok = prepared[code]
            t, e = index.get(t_day), index.get(e_day)
            if t is None or e is None or not ok[t]:
                continue
            g_up = gm > a[0] and gm > b[0]
            dd = g_up and om > a[1] and om > b[1]
            rec = {}
            for h in HORIZONS:
                end = min(e + h, len(dates) - 1)
                ret = float(adj[end] / adj[e] - 1)
                rec[h] = ret - (mlevel[mpos[e_day] + h] / mlevel[mpos[e_day]] - 1)
            groups["DD" if dd else "other"].append(rec)
            if g_up:
                groups["G"].append(rec)
            if dd:
                overlap[0] += 1
                overlap[1] += entry_ok(code, t)
        batch = {"quarter": f"{year}Q{season}", "signal": t_day.isoformat(), "entry": e_day.isoformat(),
                 "n": {k_: len(v) for k_, v in groups.items()}, "dd_in_entry": overlap[1]}
        for h in HORIZONS:
            for k_, v in groups.items():
                batch[f"{k_}_ex{h}"] = statistics.fmean(x[h] for x in v) if v else None
            for other in ("other", "G"):
                if batch.get(f"DD_ex{h}") is not None and batch.get(f"{other}_ex{h}") is not None:
                    batch[f"DD_minus_{other}_{h}"] = batch[f"DD_ex{h}"] - batch[f"{other}_ex{h}"]
        batches.append(batch)

    def agg(rows, key):
        xs = [b[key] for b in rows if b.get(key) is not None]
        if not xs:
            return None
        return {"mean": statistics.fmean(xs), "se": statistics.stdev(xs) / math.sqrt(len(xs)) if len(xs) > 1 else None,
                "batches": len(xs), "positive": sum(x > 0 for x in xs) / len(xs)}

    parts = {"2014-2018": [b for b in batches if b["entry"] < SPLIT], "2019-": [b for b in batches if b["entry"] >= SPLIT]}
    summary = {"registeredAt": REGISTERED_AT, "batches": len(batches), "parts": {}}
    checks = {}
    keys = [f"{g}_ex{h}" for g in ("DD", "G", "other") for h in HORIZONS] + [f"DD_minus_{o}_{h}" for o in ("other", "G") for h in HORIZONS]
    for name, rows in parts.items():
        p = {key: agg(rows, key) for key in keys}
        dd_n = sum(b["n"].get("DD", 0) for b in rows)
        p["dd_total"] = dd_n
        p["avg_counts"] = {g: statistics.fmean(b["n"].get(g, 0) for b in rows) for g in ("DD", "G", "other")} if rows else None
        p["overlap_with_entry"] = sum(b["dd_in_entry"] for b in rows) / dd_n if dd_n else None
        summary["parts"][name] = p
        ex60 = (p["DD_ex60"] or {}).get("mean")
        checks[name] = {"DD_ex60": ex60, "overlap": p["overlap_with_entry"],
                        "pass": ex60 is not None and ex60 > 0.02 and p["overlap_with_entry"] is not None and p["overlap_with_entry"] < 0.40}
    summary["checks"] = checks
    summary["decision"] = "pass" if all(c["pass"] for c in checks.values()) else "not_pass"
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "batches.json").write_text(json.dumps(batches, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"batches": len(batches), "decision": summary["decision"], "checks": checks}, ensure_ascii=False))


if __name__ == "__main__":
    main(*sys.argv[1:5])
