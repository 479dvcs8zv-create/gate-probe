#!/usr/bin/env python3
"""第 80、81 輪：總經尾端風控狀態機（T7：65%／紅燈 25%）與日圓急升加油價下跌的中度避險（T8：橘燈 45%），
把高收益債利差換成有完整歷史的 Moody's BAA 公司債利差重測。
擁有者 2026-12-16 23:22「好.都做」（網站主評級修正方案 T7、T8＝11/27 檢討第四節題目 A、B）。規則在看結果前寫定（REGISTERED_AT）。

為什麼重測、哪些不是獨立證據（寫規則前就知道）：
- 第 53 輪（2026-11-28）已照同一份檢討測過 A、B，兩個都不通過，但 FRED 的高收益債利差（BAMLH0A0HYM2）只有 2023-11 以後，
  2008、2020、2022 都沒有利差，實際只有融資條件在作用，橘燈從沒觸發。第 53 輪 README 已建議改用 BAA10Y、另外寫定門檻。
- 第 53 輪的結果（年化、最大跌幅、紅燈期間）寫規則前就看過；融資條件、日圓、油價、初領失業金的部分跟第 53 輪完全一樣，
  所以這輪只有「信用利差那部分」是新的，整體不算獨立的樣本外證據。

用法：python3 -I tools/round80_81_macro_tail_baa_backtest.py <FRED csv（第 53 輪那份）> <含 baa10y 與 bamlh0a0hym2 的 FRED csv>
      <報酬指數 url-probe 資料夾,...> <第 31 輪 score_history.csv> <輸出資料夾>

一、資料
- 跟第 53 輪相同：證交所加權報酬指數（MFI94U）、FRED IC4WSA、DCOILWTICO、DEXJPUS、TEDRATE、SOFR、IORB／IOER，公布延遲同第 53 輪
  （日資料 d＋2 天、IC4WSA d＋6 天以後才用；持股下一個交易日生效；每變動 1 成扣 0.02%）。期間同第 53 輪：2006-01～2026-10-22。
- 新：FRED BAA10Y（Moody's Baa 公司債殖利率 − 10 年美債，1986 起每日），延遲 d＋2 天。全程用 BAA10Y，不混用 2023 年以後的高收益債利差。

二、門檻換算（事先寫死，不看台股結果）
- 檢討原文的門檻是高收益債利差的變動幅度。兩條利差波動不同，用兩者「都有資料的日子」（2023-10～2026-10，台股結果用不到的資訊）換算：
  k20＝高收益債利差 20 筆變動的標準差 ÷ BAA10Y 20 筆變動的標準差；k60 同理用 60 筆變動。
- 換算後：+0.75 個百分點（20 筆）→ 0.75 ÷ k20；+0.50（60 筆）→ 0.50 ÷ k60；+0.30（20 筆，橘燈）→ 0.30 ÷ k20。
- 另列（只列數字、不做判斷）：k 乘 0.75、1.25 兩種，看門檻鬆緊對結果的影響。

三、規則（其餘照第 53 輪，也就是照檢討原文）
- T7 紅燈（任一）：1. BAA10Y − 前 20 筆最低 ≥ 0.75÷k20；2. 融資（2018-03 以前 TED > 0.75%；之後 SOFR − IORB／IOER > 0.05 且連續 3 筆，
  排除季底前後與 4/15～4/17、9/15～9/17）；3. IC4WSA ≥ 前 52 週最低 × 1.12，而且 BAA10Y − 前 60 筆最低 ≥ 0.50÷k60。
  紅燈時 25%；三個都不成立連續 10 個交易日後回到 65%。
- T8 橘燈（在 T7 上加）：日圓 5 筆內升值 ≥ 3%，而且 WTI 20 筆內跌 ≥ 15%、BAA10Y 20 筆內擴大 ≥ 0.30÷k20 → 45%。
  解除：BAA10Y 連續 5 筆沒有創 20 筆新高，而且日圓 5 筆升幅 < 1.5%。紅燈優先。

四、比較與事先寫定的判斷（主判斷用報酬指數；價格指數只列數字；分 2006–2015、2016–2026-10）
- 第 80 輪（T7）：兩段都「最大跌幅（絕對值）≤ 固定 65% 的 75%」且「年化 ≥ 固定 65%」→ 支持（同第 53 輪）。
- 第 81 輪（T8）：兩段都「Calmar（年化 ÷ 最大跌幅絕對值）與 Sharpe（日報酬平均 ÷ 標準差 × √252，現金 0 報酬）
  都高於 T7，也都高於固定 65%」→ 支持。（檢討原文要求 Calmar 和 Sharpe；第 53 輪只看了 Calmar。）
- 另列：網站現行 D10、第 53 輪原版 A、B（高收益債利差版）。
- 結果只寫進 gate-probe；網站規則要擁有者看過、同意後才改。
"""
import json
import math
import statistics
import sys
from bisect import bisect_right
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from round33_backtest import macro, simulate, weight_rules  # noqa: E402
from round53_macro_tail_backtest import D, Series, load_fred, load_return_index, quarter_end_or_tax  # noqa: E402
from round53_macro_tail_backtest import states as states53  # noqa: E402

REGISTERED_AT = "2026-12-16 23:35 台北"
SPLIT = D(2016, 1, 1)


def scale_factors(rows_hy, rows_baa):
    baa = dict(rows_baa)
    joint = [(d, v, baa[d]) for d, v in rows_hy if d in baa]
    out = {}
    for w in (20, 60):
        dh = [joint[i][1] - joint[i - w][1] for i in range(w, len(joint))]
        db = [joint[i][2] - joint[i - w][2] for i in range(w, len(joint))]
        out[w] = statistics.stdev(dh) / statistics.stdev(db)
    return out, len(joint), joint[0][0].isoformat(), joint[-1][0].isoformat()


def states(days, fred, th1, th3, th_orange):
    cs = Series(fred["baa10y"], 2)
    claims = Series(fred["ic4wsa"], 6)
    oil = Series(fred["dcoilwtico"], 2)
    jpy = Series(fred["dexjpus"], 2)
    ted = Series(fred["tedrate"], 2)
    sofr = Series(fred["sofr"], 2)
    pol = {d: v for d, v in fred.get("ioer", [])}
    pol.update({d: v for d, v in fred.get("iorb", [])})
    pol_dates = sorted(pol)
    out_a, out_b, why = [], [], []
    red, calm, orange = False, 0, False
    for t in days:
        nh = cs.upto(t)
        hv = cs.vals[:nh]
        c1 = nh >= 21 and hv[-1] - min(hv[-21:-1]) >= th1
        if t < D(2018, 4, 1):
            nt = ted.upto(t)
            c2 = nt >= 1 and ted.vals[nt - 1] > 0.75
        else:
            ns = sofr.upto(t)
            spreads = []
            for k in range(ns - 1, -1, -1):
                d = sofr.dates[k]
                if quarter_end_or_tax(d):
                    continue
                j = bisect_right(pol_dates, d) - 1
                if j < 0:
                    break
                spreads.append(sofr.vals[k] - pol[pol_dates[j]])
                if len(spreads) == 3:
                    break
            c2 = len(spreads) == 3 and all(s > 0.05 for s in spreads)
        nc = claims.upto(t)
        cv = claims.vals[:nc]
        c3 = nc >= 53 and nh >= 61 and cv[-1] >= 1.12 * min(cv[-53:-1]) and hv[-1] - min(hv[-61:-1]) >= th3
        if c1 or c2 or c3:
            red, calm = True, 0
        elif red:
            calm += 1
            if calm >= 10:
                red = False
        why.append("".join(s for s, c in (("1", c1), ("2", c2), ("3", c3)) if c))
        out_a.append(0.25 if red else 0.65)
        nj, no = jpy.upto(t), oil.upto(t)
        jv, ov = jpy.vals[:nj], oil.vals[:no]
        jpy5 = jv[-1] / jv[-6] - 1 if nj >= 6 else None
        trig = (jpy5 is not None and jpy5 <= -0.03 and no >= 21 and ov[-1] / ov[-21] - 1 <= -0.15 and nh >= 21 and hv[-1] - hv[-21] >= th_orange)
        if trig:
            orange = True
        elif orange and nh >= 25 and jpy5 is not None:
            no_new_high = all(hv[k] < max(hv[k - 20:k]) for k in range(nh - 5, nh))
            if no_new_high and -jpy5 < 0.015:
                orange = False
        out_b.append(0.25 if red else 0.45 if orange else 0.65)
    return out_a, out_b, why


def sharpe(dates, rets, weights, lo=None, hi=None, cost=0.0002):
    xs, prev = [], None
    for i in range(1, len(dates)):
        d = dates[i]
        if (lo and d < lo) or (hi and d > hi) or rets[i] is None:
            continue
        w = weights[i - 1]
        c = cost * abs(w - prev) * 10 if prev is not None else 0.0
        xs.append(w * rets[i] - c)
        prev = w
    sd = statistics.pstdev(xs)
    return statistics.fmean(xs) / sd * math.sqrt(252) if sd > 0 else None


def spans(days, w, level):
    out, start = [], None
    for d, x in zip(days, w):
        if x == level and start is None:
            start = d
        if x != level and start is not None:
            out.append((start.isoformat(), d.isoformat()))
            start = None
    if start:
        out.append((start.isoformat(), days[-1].isoformat()))
    return out


def main(fred_csv, baa_csv, return_folders, score_csv, out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    tri = load_return_index(return_folders)
    fred = load_fred(fred_csv)
    extra = load_fred(baa_csv)
    fred["baa10y"] = extra["baa10y"]
    k, n_joint, j0, j1 = scale_factors(extra["bamlh0a0hym2"], extra["baa10y"])
    mdates, mma, taiex = macro(score_csv)
    d10 = weight_rules(mdates, mma)["D10"]
    end = mdates[-1]
    days = [d for d in sorted(tri) if d <= end]
    rets = [None] + [tri[days[i]] / tri[days[i - 1]] - 1 for i in range(1, len(days))]
    price = {d: v for d, v in zip(mdates, taiex)}
    prets = [None] + [(price[days[i]] / price[days[i - 1]] - 1) if days[i] in price and days[i - 1] in price else None for i in range(1, len(days))]
    variants = {}
    for name, f in (("main", 1.0), ("k_x0.75", 0.75), ("k_x1.25", 1.25)):
        th = (0.75 / (k[20] * f), 0.50 / (k[60] * f), 0.30 / (k[20] * f))
        wa, wb, why = states(days, fred, *th)
        variants[name] = {"thresholds_pp": th, "A": wa, "B": wb, "why": why}
    a53, b53 = states53(days, fred)
    wd10 = [d10[bisect_right(mdates, d) - 1] if bisect_right(mdates, d) > 0 else 0.65 for d in days]
    rules = {"fixed65": [0.65] * len(days), "D10": wd10, "A53_hy": a53, "B53_hy": b53}
    for name, v in variants.items():
        rules[f"T7_{name}"], rules[f"T8_{name}"] = v["A"], v["B"]
    m = variants["main"]
    trig = {}
    for w in m["why"]:
        for c in w:
            trig[c] = trig.get(c, 0) + 1
    summary = {"registeredAt": REGISTERED_AT, "days": len(days), "first": days[0].isoformat(), "last": days[-1].isoformat(),
               "scale": {"k20": k[20], "k60": k[60], "joint_obs": n_joint, "joint_from": j0, "joint_to": j1},
               "thresholds_pp": {n: v["thresholds_pp"] for n, v in variants.items()},
               "redShare": sum(x == 0.25 for x in m["A"]) / len(days), "orangeShare": sum(x == 0.45 for x in m["B"]) / len(days),
               "trigger_days": trig, "redSpans": spans(days, m["A"], 0.25), "orangeSpans": spans(days, m["B"], 0.45), "parts": {}}
    for asset, r in (("total_return", rets), ("price", prets)):
        for pname, lo, hi in (("2006-2015", None, D(2015, 12, 31)), ("2016-", SPLIT, None), ("all", None, None)):
            for key, w in rules.items():
                res = simulate(days, r, w, lo, hi)
                res["calmar"] = res["cagr"] / abs(res["mdd"]) if res["mdd"] else None
                res["sharpe"] = sharpe(days, r, w, lo, hi)
                summary["parts"][f"{asset}|{pname}|{key}"] = res
    checks = {"round80_T7": {}, "round81_T8": {}}
    for pname in ("2006-2015", "2016-"):
        g = lambda key: summary["parts"][f"total_return|{pname}|{key}"]  # noqa: E731
        f, a, b = g("fixed65"), g("T7_main"), g("T8_main")
        checks["round80_T7"][pname] = {"mdd_ratio": abs(a["mdd"]) / abs(f["mdd"]), "cagr_diff": a["cagr"] - f["cagr"],
                                       "pass": abs(a["mdd"]) <= 0.75 * abs(f["mdd"]) and a["cagr"] >= f["cagr"]}
        checks["round81_T8"][pname] = {"calmar": [b["calmar"], a["calmar"], f["calmar"]], "sharpe": [b["sharpe"], a["sharpe"], f["sharpe"]],
                                       "pass": b["calmar"] > a["calmar"] and b["calmar"] > f["calmar"] and b["sharpe"] > a["sharpe"] and b["sharpe"] > f["sharpe"]}
    summary["checks"] = checks
    summary["decision"] = {key: "supported" if all(x["pass"] for x in v.values()) else "not_supported" for key, v in checks.items()}
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"decision": summary["decision"], "checks": checks, "scale": summary["scale"], "redShare": summary["redShare"],
                      "orangeShare": summary["orangeShare"], "redSpans": len(summary["redSpans"]), "orangeSpans": len(summary["orangeSpans"])}, ensure_ascii=False))


if __name__ == "__main__":
    main(*sys.argv[1:6])
