#!/usr/bin/env python3
"""第 54 輪：用「已公布的月營收 × 近 4 季每元營收賺多少 EPS」估單季 EPS，準不準。
擁有者 2026-11-28 23:08「好」（參考「台股 AI 雷達」App：月營收 × 近 4 季淨利率最低／平均／最高 → 下一季 EPS）。
規則在看結果前寫定（REGISTERED_AT）。

用法：python3 -I tools/round54_eps_estimate_backtest.py <eps.csv.gz> <revenue.csv.gz> <輸出資料夾>

一、資料
- EPS：gate-probe results/backtest-data/eps/eps.csv.gz（公開資訊觀測站綜合損益表彙總的「基本每股盈餘」，年度累計；
  上市＋上櫃，2013Q1～2026Q2；2026Q3 只有 60 家，不用）。單季＝本季累計 − 上一季累計（上一季缺就不算）。
- 月營收：gate-probe results/backtest-data/revenue/revenue.csv.gz。單季營收＝該季 3 個月合計（3 個月都要有、合計 > 0）。
- 兩份都是「現在的版本」，含公司事後更正；結果須註明。

二、估計方法（照 App 的做法，改成不需要股數）
- 每元營收 EPS：k＝單季 EPS ÷ 單季營收（等於「歸屬母公司淨利率 ÷ 股數」；股數不變時和 App 的算法相同）。
- 估計日：該季第 3 個月營收公布後（M＋1 月 11 日）。這時候前 4 季財報都已過法定期限（Q1 5/15、Q2 8/14、Q3 11/14、年報 3/31），
  所以用前 4 季的 k，不偷看。
- 主估計 A＝本季營收 × 前 4 季 k 的平均；區間＝本季營收 × 前 4 季 k 的最低～最高。
- 比較對象（不用模型的簡單猜法）：B1＝上一季 EPS；B2＝去年同季 EPS。
- 另列（只列數字，不參與判斷）：B3＝去年同季 EPS × 本季營收 ÷ 去年同季營收；A2＝只用前 2 個月營收 × 1.5 的 A。
- 樣本：前 4 季 EPS、營收都有，本季 EPS、營收都有。誤差只算實際單季 EPS 絕對值 ≥ 0.3 元的（太接近 0 時百分比沒意義；另列全部樣本的元差）。

三、指標（每季一批，先算每批中位數，再對批次平均；分 2014–2019、2020–2026Q2）
- 誤差％＝|估計 − 實際| ÷ |實際|，取中位數。
- 誤差在 ±20% 內的比例。
- 區間命中率：實際落在 A 的最低～最高之間的比例。
- 方向命中率：估計和實際「比上一季高或低」同方向的比例（A 和 B2 比；B1 沒有方向）。

四、事先寫定的判斷
- 兩段都滿足「A 的誤差％中位數 ≤ 0.85 ×（B1、B2 兩者較小的那個）」→ 支持：網站可以顯示這個估計（只當參考，附區間與歷史誤差）。
- 否則不支持：估計沒有比「直接看上一季或去年同季」好到值得顯示，網站不加。
- 結果只寫進 gate-probe；網站要擁有者看過、同意後才加。
"""
import csv
import gzip
import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path

REGISTERED_AT = "2026-11-28 23:24 台北"
PERIODS = (("2014-2019", (2014, 1), (2019, 4)), ("2020-2026Q2", (2020, 1), (2026, 2)))
MIN_ABS_EPS = 0.3


def prev_q(y, q, n=1):
    k = y * 4 + (q - 1) - n
    return k // 4, k % 4 + 1


def load_eps(path):
    ytd = defaultdict(dict)  # (年, 季) -> 代號 -> 累計 EPS
    count = defaultdict(int)
    with gzip.open(path, "rt", newline="") as f:
        for r in csv.DictReader(f):
            try:
                y, q, v = int(r["roc_year"]) + 1911, int(r["season"]), float(r["eps_ytd"])
            except ValueError:
                continue
            ytd[(y, q)][r["code"]] = v
            count[(y, q)] += 1
    single = defaultdict(dict)
    for (y, q), rows in ytd.items():
        if count[(y, q)] < 500:   # 2026Q3 只有 60 家
            continue
        for code, v in rows.items():
            if q == 1:
                single[(y, q)][code] = v
            else:
                p = ytd.get((y, q - 1), {}).get(code)
                if p is not None:
                    single[(y, q)][code] = v - p
    return single


def load_revenue(path):
    months = defaultdict(dict)  # 代號 -> (年, 月) -> 營收
    with gzip.open(path, "rt", newline="") as f:
        for r in csv.DictReader(f):
            try:
                months[r["code"]][(int(r["month"][:4]), int(r["month"][5:7]))] = float(r["revenue"])
            except ValueError:
                continue
    return months


def quarter_revenue(m, y, q, first_n=3):
    vals = [m.get((y, 3 * (q - 1) + k)) for k in range(1, first_n + 1)]
    if any(v is None for v in vals):
        return None
    s = sum(vals)
    return s if s > 0 else None


def main(eps_path, rev_path, out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    eps = load_eps(eps_path)
    rev = load_revenue(rev_path)
    recs = []
    for (y, q) in sorted(eps):
        if (y, q) < (2014, 1) or (y, q) > (2026, 2):
            continue
        for code, actual in eps[(y, q)].items():
            m = rev.get(code)
            if not m:
                continue
            r0 = quarter_revenue(m, y, q)
            if r0 is None:
                continue
            past = []
            for n in range(1, 5):
                py, pq = prev_q(y, q, n)
                e, r = eps.get((py, pq), {}).get(code), quarter_revenue(m, py, pq)
                if e is None or r is None:
                    break
                past.append((e, r))
            if len(past) < 4:
                continue
            ks = [e / r for e, r in past]
            a = r0 * statistics.fmean(ks)
            lo, hi = r0 * min(ks), r0 * max(ks)
            r2 = quarter_revenue(m, y, q, 2)
            a2 = r2 * 1.5 * statistics.fmean(ks) if r2 else None
            b1, b2 = past[0][0], past[3][0]
            b3 = b2 * r0 / past[3][1]
            recs.append({"q": (y, q), "code": code, "actual": actual, "A": a, "lo": lo, "hi": hi, "A2": a2, "B1": b1, "B2": b2, "B3": b3})

    def batch_stats(rows):
        big = [r for r in rows if abs(r["actual"]) >= MIN_ABS_EPS]
        res = {"n": len(rows), "n_big": len(big)}
        for k in ("A", "A2", "B1", "B2", "B3"):
            errs = [abs(r[k] - r["actual"]) / abs(r["actual"]) for r in big if r[k] is not None]
            res[k] = {"median_pct_err": statistics.median(errs) if errs else None,
                      "within20": sum(e <= 0.2 for e in errs) / len(errs) if errs else None,
                      "median_abs_err_all": statistics.median([abs(r[k] - r["actual"]) for r in rows if r[k] is not None]) if rows else None}
        res["range_hit"] = sum(r["lo"] <= r["actual"] <= r["hi"] for r in rows) / len(rows) if rows else None
        for k in ("A", "B2"):
            d = [(r[k] - r["B1"], r["actual"] - r["B1"]) for r in big if r[k] is not None and r[k] != r["B1"] and r["actual"] != r["B1"]]
            res[k]["direction_hit"] = sum((x > 0) == (z > 0) for x, z in d) / len(d) if d else None
        return res

    by_q = defaultdict(list)
    for r in recs:
        by_q[r["q"]].append(r)
    per_q = {f"{y}Q{q}": batch_stats(v) for (y, q), v in sorted(by_q.items())}
    summary = {"registeredAt": REGISTERED_AT, "records": len(recs), "quarters": len(per_q), "parts": {}, "checks": {}}

    def avg(vals):
        vals = [v for v in vals if v is not None]
        return statistics.fmean(vals) if vals else None

    for name, lo, hi in PERIODS:
        qs = [s for (y, q), s in ((k, per_q[f"{k[0]}Q{k[1]}"]) for k in sorted(by_q)) if lo <= (y, q) <= hi]
        part = {"quarters": len(qs), "records": sum(s["n"] for s in qs), "records_big": sum(s["n_big"] for s in qs),
                "range_hit": avg(s["range_hit"] for s in qs)}
        for k in ("A", "A2", "B1", "B2", "B3"):
            part[k] = {m: avg(s[k].get(m) for s in qs) for m in ("median_pct_err", "within20", "median_abs_err_all", "direction_hit") if m != "direction_hit" or k in ("A", "B2")}
        summary["parts"][name] = part
        best = min(part["B1"]["median_pct_err"], part["B2"]["median_pct_err"])
        summary["checks"][name] = {"A": part["A"]["median_pct_err"], "best_naive": best, "ratio": part["A"]["median_pct_err"] / best,
                                   "pass": part["A"]["median_pct_err"] <= 0.85 * best}
    summary["decision"] = "supported" if all(c["pass"] for c in summary["checks"].values()) else "not_supported"
    summary["perQuarter"] = per_q
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"decision": summary["decision"], "checks": summary["checks"]}, ensure_ascii=False))


if __name__ == "__main__":
    main(*sys.argv[1:4])
