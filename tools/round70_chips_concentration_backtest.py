#!/usr/bin/env python3
"""第 70 輪：已核准的進場條件，再加「籌碼集中」有沒有比較好？
擁有者 2026-12-08 17:29「籌碼面 千張大戶增加 百張以下散戶減少」、17:31「好」（同意先登記再回測）。

REGISTERED_AT = "2026-12-08 17:33 台北"（規則在看結果前寫定，先 commit、push 再跑）

用法：python3 -I tools/round70_chips_concentration_backtest.py <股價資料夾> <營收 revenue.csv.gz> <集保 results/tdcc> <輸出資料夾>

一、資料
- 集保：results/tdcc/history/<代號>.csv（301 檔：2026-07～10 成交金額最大的 300 檔＋追蹤股，2025-11-14 起每週），
  再接上 results/tdcc/summary/<日期>.csv（全部股票，每週）。同一週兩邊都有時用 history。
- 千張大戶＝ge1000_pct（1,000 張以上占比）。散戶用 le50_pct（50 張以下占比）：history 只有這一欄，沒有「100 張以下」，
  所以回測用 50 張以下代替 100 張以下（搜尋器畫面用 100 張以下；兩者高度相關，但不完全相同，報告要寫明）。
- 只用 301 檔 history 股票（全部股票只有 5 週，太短）。

二、事件（每週一次）
- 訊號週 d＝集保資料日期（週五）。進場日＝d 之後的第一個交易日，以收盤進場（集保在週末前公布）。
- 籌碼集中（主要）：d 比前一週，千張大戶占比增加（> 0）且 50 張以下占比減少（< 0）。
  次要（只列出、不做判斷）：d 比 4 週前，同樣定義。
- 進場條件（已核准，同搜尋器 tools/stock_scan.py 的 evaluate）：技術強＋營收成長＋均線排列強，用進場日（含）以前的資料。
- 合格：收盤 ≥ 10 元、前 20 日平均成交金額 ≥ 1,000 萬、三項都能判斷（不判斷的不算）。

三、結果
- 之後 5、10、20 個交易日的還原報酬；超額＝減同一進場日所有合格的 301 檔股票平均（等權）。
- 組 A＝進場條件成立且籌碼集中；組 B＝進場條件成立但籌碼不集中。另列所有合格股票：集中 vs 不集中。
- 列平均超額、標準誤、勝率（超額 > 0 的比例），分前半（進場日 ≤ 2026-04-30）、後半。
- 不扣交易成本（一買一賣約 0.585%）。同一檔每週都可能出現，樣本彼此重疊，標準誤偏小。

四、判斷（事先寫定）
- 「支持」要全部成立：A、B 各至少 30 筆；20 日超額 A − B ≥ +1.0 點；20 日勝率 A − B ≥ +3 點；前半、後半的 20 日超額差都 > 0。
- A 或 B 少於 30 筆 →「資料不足」；其他 →「不支持」。
- 不管結果，都只是一年、301 檔、空頭不完整的初步結果；改規則要擁有者同意。
"""
import csv
import datetime as dt
import json
import math
import sys
from bisect import bisect_right
from collections import defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from stock_signal_backtest import load  # noqa: E402
from round33_backtest import revenue_index  # noqa: E402
from stock_scan import evaluate, recent_folder  # noqa: E402

D = dt.date
REGISTERED_AT = "2026-12-08 17:33 台北"
SPLIT = D(2026, 4, 30)


def tdcc_weeks(folder):
    folder = Path(folder)
    codes = {p.stem for p in (folder / "history").glob("*.csv")}
    data = defaultdict(dict)  # code -> {date: (big, small)}
    for p in sorted((folder / "summary").glob("*.csv")):
        for r in csv.DictReader(open(p)):
            if r["code"] in codes:
                data[r["code"]][r["date"]] = (float(r["ge1000_pct"]), float(r["le50_pct"]))
    for code in codes:
        for r in csv.DictReader(open(folder / "history" / f"{code}.csv")):
            data[code][r["date"]] = (float(r["ge1000_pct"]), float(r["le50_pct"]))
    return data


def main(price_folder, revenue_path, tdcc_folder, out):
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    series, _ = load(recent_folder(price_folder))
    rev = revenue_index(revenue_path)
    td = tdcc_weeks(tdcc_folder)
    recs = []  # (entry_date, code, base, conc1, conc4, f5, f10, f20)
    for code, weeks in td.items():
        key = ("twse", code) if ("twse", code) in series else ("tpex", code)
        rows = series.get(key)
        if not rows:
            continue
        rdates = [r[0] for r in rows]
        ws = sorted(weeks)
        for k in range(1, len(ws)):
            d = D(int(ws[k][:4]), int(ws[k][4:6]), int(ws[k][6:]))
            i = bisect_right(rdates, d)
            if i >= len(rows) or i < 130 or i + 20 >= len(rows):
                continue
            if (rdates[i] - d).days > 7:
                continue
            ev = evaluate(rows[:i + 1], rev.get(key, []), {}, rdates[i])
            if ev["close"] < 10 or ev["val20"] < 10 or None in (ev["tech_strong"], ev["rev_growth"], ev["align_strong"]):
                continue
            base = ev["verdict"] == "entry"
            b0, s0 = weeks[ws[k]]; b1, s1 = weeks[ws[k - 1]]
            conc1 = b0 - b1 > 0 and s0 - s1 < 0
            conc4 = None
            if k >= 4:
                b4, s4 = weeks[ws[k - 4]]; conc4 = b0 - b4 > 0 and s0 - s4 < 0
            # 還原報酬：用 signals 的還原價（evaluate 內部已算；這裡重算一次整段）
            from stock_signal_backtest import signals
            _, _, adj, *_ = signals(rows[:i + 21])
            fw = [adj[i + h] / adj[i] - 1 for h in (5, 10, 20)]
            recs.append((rdates[i], code, base, conc1, conc4, *fw))
    by_day = defaultdict(list)
    for r in recs:
        by_day[r[0]].append(r)
    mean = {h: {d: float(np.mean([x[5 + h] for x in v])) for d, v in by_day.items()} for h in range(3)}

    def stat(xs, h):
        e = np.array([x[5 + h] - mean[h][x[0]] for x in xs])
        if len(e) == 0:
            return None
        return {"n": len(e), "ex": float(e.mean()), "se": float(e.std(ddof=1) / math.sqrt(len(e))) if len(e) > 1 else None, "win": float((e > 0).mean())}

    lines = []; p = lines.append; res = {"registered_at": REGISTERED_AT}
    p(f"# 第 70 輪：進場條件＋籌碼集中（登記 {REGISTERED_AT}）")
    p(f"事件 {len(recs):,} 筆（{len({r[1] for r in recs})} 檔、{len(by_day)} 個進場日，{min(by_day)}～{max(by_day)}）")
    groups = [
        ("A 進場條件＋籌碼集中（一週）", lambda r: r[2] and r[3]),
        ("B 進場條件＋籌碼不集中（一週）", lambda r: r[2] and not r[3]),
        ("進場條件＋籌碼集中（四週，次要）", lambda r: r[2] and r[4] is True),
        ("進場條件＋籌碼不集中（四週，次要）", lambda r: r[2] and r[4] is False),
        ("所有合格：籌碼集中（一週）", lambda r: r[3]),
        ("所有合格：籌碼不集中（一週）", lambda r: not r[3]),
        ("所有合格：進場條件成立", lambda r: r[2]),
    ]
    periods = [("全期", lambda r: True), ("前半（≤2026-04-30）", lambda r: r[0] <= SPLIT), ("後半", lambda r: r[0] > SPLIT)]
    for pname, pf in periods:
        p(f"\n## {pname}")
        p("組 | 筆數 | 5日超額 | 10日超額 | 20日超額（±標準誤） | 20日勝率")
        for gname, gf in groups:
            xs = [r for r in recs if pf(r) and gf(r)]
            s = [stat(xs, h) for h in range(3)]
            res[f"{pname}|{gname}"] = s
            if not xs:
                p(f"{gname} | 0 | | | |"); continue
            se = f" ± {s[2]['se']*100:.2f}" if s[2]["se"] is not None else ""
            p(f"{gname} | {len(xs):,} | {s[0]['ex']*100:+.2f}% | {s[1]['ex']*100:+.2f}% | {s[2]['ex']*100:+.2f}%{se} | {s[2]['win']*100:.1f}%")
    A = res["全期|A 進場條件＋籌碼集中（一週）"]; B = res["全期|B 進場條件＋籌碼不集中（一週）"]
    if not A[2] or not B[2] or A[2]["n"] < 30 or B[2]["n"] < 30:
        verdict = "資料不足"
    else:
        d20 = (A[2]["ex"] - B[2]["ex"]) * 100; dw = (A[2]["win"] - B[2]["win"]) * 100
        halves = []
        for pn in ("前半（≤2026-04-30）", "後半"):
            a = res[f"{pn}|A 進場條件＋籌碼集中（一週）"][2]; b = res[f"{pn}|B 進場條件＋籌碼不集中（一週）"][2]
            halves.append(None if not a or not b else (a["ex"] - b["ex"]) * 100)
        ok = d20 >= 1.0 and dw >= 3.0 and all(h is not None and h > 0 for h in halves)
        verdict = "支持" if ok else "不支持"
        p(f"\n20 日超額差 A − B：{d20:+.2f} 點；勝率差 {dw:+.1f} 點；前半／後半超額差 "
          + "／".join("無" if h is None else f"{h:+.2f}" for h in halves))
    res["verdict"] = verdict
    p(f"\n事先寫定的判斷：**{verdict}**")
    p("限制：只有一年、301 檔大型股；散戶用 50 張以下代替 100 張以下；每週樣本重疊；不扣交易成本（約 0.585%）。")
    (out / "output.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (out / "summary.json").write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str))
    print("\n".join(lines))


if __name__ == "__main__":
    main(*sys.argv[1:])
