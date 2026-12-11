#!/usr/bin/env python3
"""第 72 輪：網站主評級修正方案（2026-12-12 文件 R1～R4）的「趨勢狀態評級 A～D」是否由高到低排好，並和舊的估值評級比。
擁有者 2026-12-12 04:48 台北「同步進行」（指修正方案的回測）。規則在看結果前寫定並 commit、push（REGISTERED_AT）。只回測，不改網站。

用法：python3 -I tools/round72_trend_rating_backtest.py <股價資料夾> <營收 revenue.csv.gz> <第 38 輪 records.csv.gz> <輸出資料夾>

一、樣本（同第 49 輪）：上市＋上櫃 4 碼普通股（含下市），還原價；每 5 個交易日評一次；
    合格＝收盤 ≥ 10 元、前 20 日均額 ≥ 1,000 萬、技術訊號算得出來、至少 121 筆歷史。
二、分級（依序判斷，先符合先算；修正方案 R2～R4）
- D：收盤 < 20 日線，而且 < 60 日線。
- C：收盤 < 20 日線（仍在 60 日線上）。
- A：進場三條件（網站現行，同第 48、49 輪：技術題過、均線分數 ≥ 3、近 3 月營收年增平均 > 10%（75 天內公告）、
     5 日與 10 日線都在 20 日與 120 日線之上）。
- B：其餘（收盤在 20 日線上、未達進場三條件）。
  和第 49 輪的差別：A 不再用毛利率拆成 A／B+（第 48、49 輪顯示沒差）。
三、報酬（依修正方案與第 57～66 輪審查的兩點）
- 訊號日 t 收盤判斷，t+1 收盤進場；看之後 20、60、120 個交易日（t+1 → t+1+h）的還原報酬。
- 不在分組前剔除個股的未來缺值：股票中途下市就算到最後一筆（含下市損失）。
  只依「整個市場日曆」排除最後幾天（t+1+h 超過資料最後一天的評估日，不分個股、各期限分開算）。
- 超額＝該股報酬 − 同一天所有合格股票平均（等權）；先算每月平均、再對月平均；標準誤 × √(h/20) 粗估重疊。
四、分段：2006–2015、2016–最後（修正方案 T1）。另列 2019–最後（對照第 49 輪，只列數字）。
五、和舊評級比（2019 起）：第 38 輪紀錄（每 20 個交易日一次）的 CUR_ma（網站現行估值＋均線降級），
    只取 divergent=no 且有評級的（網站本來就評的）。同一批（日期、股票）再算新評級，比兩者 60、120 日超額
    （超額仍用同一天全部合格股票平均）。分 2019–2021、2022–最後（同第 38 輪）。
六、事先寫定的判斷
1. 主判斷（修正方案 T1）：2006–2015 與 2016– 兩段，20 日與 60 日超額都嚴格 A > B > C > D。
2. 幅度：兩段 20 日 A − D（同月配對）≥ +1.0 個百分點（同第 49 輪門檻）。
3. 1、2 都通過 → 支持把主評級改成這個 A～D。任一不通過 → 不支持照原樣上線。
4. 和舊評級比：2019–2021、2022– 兩段，120 日「新 A − 新 D」減「舊 (A、B+) − 舊 (C、D)」都 ≥ +1.0 個百分點
   → 新評級的分辨力比舊評級好。（60 日同樣列出，只列數字。）
5. 其他只列數字：120 日的排序、各級占比、60 日最差 5%、2019– 一段、舊評級五級的排序。
結果只寫進 gate-probe（新分支）；網站規則要擁有者看過、同意後才改。
"""
import csv
import datetime as dt
import gzip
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

REGISTERED_AT = "2026-12-12 04:52 台北"
D = dt.date
HORIZONS = (20, 60, 120)
TIERS = ("A", "B", "C", "D")
PERIODS = (("2006-2015", D(2006, 1, 1), D(2016, 1, 1)), ("2016-", D(2016, 1, 1), D(2100, 1, 1)), ("2019-", D(2019, 1, 1), D(2100, 1, 1)))
OLD_PERIODS = (("2019-2021", D(2019, 1, 1), D(2022, 1, 1)), ("2022-", D(2022, 1, 1), D(2100, 1, 1)))


def load_old(path):
    out = {}
    with gzip.open(path, "rt", newline="") as f:
        for r in csv.DictReader(f):
            if r["divergent"] == "no" and r["CUR_ma"]:
                out[(D.fromisoformat(r["date"]), r["code"])] = r["CUR_ma"]
    return out


def main(price_folder, revenue_path, old_path, out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    series, _ = load(price_folder)
    rev = revenue_index(revenue_path)
    old = load_old(old_path)
    old_days = {d for d, _ in old}
    cal = sorted({d for rows in series.values() for d, *_ in rows})
    cal_pos = {d: k for k, d in enumerate(cal)}
    eval_days = set(cal[::5])
    last = len(cal) - 1
    recs = []      # (date, tier, {h: ret or None})
    old_all = defaultdict(list)  # 舊評級日：當天全部合格股票的報酬（算超額基準）
    old_recs = []  # (date, new_tier, old_tier, {h: ret})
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
            in_main = d in eval_days
            if not in_main and d not in old_days:
                continue
            if close[i] < 10 or val20[i] < 1e7 or math.isnan(score[i]) or math.isnan(tech[i]):
                continue
            m5, m10, m20, m60, m120 = ma(5, i), ma(10, i), ma(20, i), ma(60, i), ma(120, i)
            c = adj[i]
            j = bisect_right(rvd, d) - 1
            entry = (tech[i] == 0 and score[i] >= 3 and j >= 0 and (d - rv[j][0]).days <= 75 and rv[j][1] > 10
                     and m5 > m20 and m10 > m20 and m5 > m120 and m10 > m120)
            tier = "D" if c < m20 and c < m60 else "C" if c < m20 else "A" if entry else "B"
            p = cal_pos[d]
            base = adj[i + 1]
            ret = {h: (adj[min(i + 1 + h, n - 1)] / base - 1) if p + 1 + h <= last else None for h in HORIZONS}
            if in_main:
                recs.append((d, tier, ret))
            if d in old_days:
                old_all[d].append(ret)
            o = old.get((d, code))
            if o is not None:
                old_recs.append((d, tier, o, ret))

    # 同一天全部合格股票平均（主樣本，用來算超額）
    day_mean = {h: {} for h in HORIZONS}
    by_day = defaultdict(list)
    for r in recs:
        by_day[r[0]].append(r)
    for d, v in by_day.items():
        for h in HORIZONS:
            xs = [x[2][h] for x in v if x[2][h] is not None]
            if xs:
                day_mean[h][d] = statistics.fmean(xs)

    def ex(d, ret, h, means):
        if ret[h] is None or d not in means[h]:
            return None
        return ret[h] - means[h][d]

    def stats(rows, h, means, col=2):
        pairs = [(r[0].isoformat()[:7], e) for r in rows if (e := ex(r[0], r[col], h, means)) is not None]
        return month_stats(pairs, h)

    def paired(a, b, h, means, col=2):
        ma_, mb = defaultdict(list), defaultdict(list)
        for rows, m in ((a, ma_), (b, mb)):
            for r in rows:
                e = ex(r[0], r[col], h, means)
                if e is not None:
                    m[r[0].isoformat()[:7]].append(e)
        ds = [statistics.fmean(ma_[k]) - statistics.fmean(mb[k]) for k in ma_ if k in mb]
        if len(ds) < 2:
            return None
        return {"mean": statistics.fmean(ds), "se": statistics.stdev(ds) / math.sqrt(len(ds)) * math.sqrt(h / 20), "months": len(ds)}

    def worst5(rows, h, means, col=2):
        xs = sorted(r[col][h] for r in rows if r[col][h] is not None)
        return xs[int(len(xs) * 0.05)] if xs else None

    summary = {"registeredAt": REGISTERED_AT, "records": len(recs), "lastDate": cal[-1].isoformat(), "parts": {}, "checks": {}}
    for name, lo, hi in PERIODS:
        rows = [r for r in recs if lo <= r[0] < hi]
        g = {t: [r for r in rows if r[1] == t] for t in TIERS}
        part = {t: {"n": len(v), "share": len(v) / len(rows), **{f"ex{h}": stats(v, h, day_mean) for h in HORIZONS},
                    "worst5_60": worst5(v, 60, day_mean)} for t, v in g.items()}
        part["A_minus_D"] = {f"ex{h}": paired(g["A"], g["D"], h, day_mean) for h in HORIZONS}
        part["B_minus_C"] = {f"ex{h}": paired(g["B"], g["C"], h, day_mean) for h in HORIZONS}
        summary["parts"][name] = part
        if name in ("2006-2015", "2016-"):
            order = {}
            for h in HORIZONS:
                m = [part[t][f"ex{h}"]["mean"] for t in TIERS]
                order[f"ex{h}"] = all(m[k] > m[k + 1] for k in range(3))
            ad = part["A_minus_D"]["ex20"]["mean"]
            summary["checks"][name] = {"order20": order["ex20"], "order60": order["ex60"], "order120_info": order["ex120"],
                                       "A_minus_D_20": ad, "c1_pass": order["ex20"] and order["ex60"], "c2_pass": ad >= 0.01}

    # 和舊評級比：超額基準＝舊評級那天全部合格股票平均（同合格條件）
    old_means = {h: {} for h in HORIZONS}
    for d, v in old_all.items():
        for h in HORIZONS:
            xs = [x[h] for x in v if x[h] is not None]
            if xs:
                old_means[h][d] = statistics.fmean(xs)
    old_rows = [(r[0], r[1], r[3], r[2]) for r in old_recs]  # (date, new_tier, ret, old_tier)
    summary["old_compare"] = {}
    for name, lo, hi in OLD_PERIODS:
        rows = [r for r in old_rows if lo <= r[0] < hi]
        new_g = {t: [r for r in rows if r[1] == t] for t in TIERS}
        old_g = {t: [r for r in rows if r[3] == t] for t in ("A", "B+", "B", "C", "D")}
        cheap = old_g["A"] + old_g["B+"]
        dear = old_g["C"] + old_g["D"]
        part = {"n": len(rows),
                "new": {t: {"n": len(v), **{f"ex{h}": stats(v, h, old_means) for h in HORIZONS}} for t, v in new_g.items()},
                "old": {t: {"n": len(v), **{f"ex{h}": stats(v, h, old_means) for h in HORIZONS}} for t, v in old_g.items()},
                "new_A_minus_D": {f"ex{h}": paired(new_g["A"], new_g["D"], h, old_means) for h in HORIZONS},
                "old_cheap_minus_dear": {f"ex{h}": paired(cheap, dear, h, old_means) for h in HORIZONS}}
        diff = {}
        for h in (60, 120):
            a, b = part["new_A_minus_D"][f"ex{h}"], part["old_cheap_minus_dear"][f"ex{h}"]
            diff[f"ex{h}"] = a["mean"] - b["mean"] if a and b else None
        part["new_minus_old_spread"] = diff
        summary["old_compare"][name] = part
        summary["checks"][f"old_{name}"] = {"spread_diff_120": diff["ex120"], "c4_pass": diff["ex120"] is not None and diff["ex120"] >= 0.01}

    ch = summary["checks"]
    main_pass = all(ch[p]["c1_pass"] and ch[p]["c2_pass"] for p in ("2006-2015", "2016-"))
    summary["decision"] = {"new_rating": "supported" if main_pass else "not_supported",
                           "better_than_old": "yes" if all(ch[f"old_{p}"]["c4_pass"] for p, *_ in OLD_PERIODS) else "no"}
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"records": len(recs), "old_records": len(old_rows), "decision": summary["decision"], "checks": ch}, ensure_ascii=False, indent=1))
    for name, *_ in PERIODS:
        p = summary["parts"][name]
        print(name, {t: (p[t]["n"], round(p[t]["share"], 3), *[round(p[t][f"ex{h}"]["mean"] * 100, 2) for h in HORIZONS], round(p[t]["worst5_60"] * 100, 1)) for t in TIERS})
    for name, *_ in OLD_PERIODS:
        p = summary["old_compare"][name]
        print(name, "new", {t: (v["n"], *[round(v[f"ex{h}"]["mean"] * 100, 2) if v[f"ex{h}"] else None for h in HORIZONS]) for t, v in p["new"].items()})
        print(name, "old", {t: (v["n"], *[round(v[f"ex{h}"]["mean"] * 100, 2) if v[f"ex{h}"] else None for h in HORIZONS]) for t, v in p["old"].items()})
        print(name, "spread new A-D", {k: v and round(v["mean"] * 100, 2) for k, v in p["new_A_minus_D"].items()},
              "old cheap-dear", {k: v and round(v["mean"] * 100, 2) for k, v in p["old_cheap_minus_dear"].items()})


if __name__ == "__main__":
    main(*sys.argv[1:5])
