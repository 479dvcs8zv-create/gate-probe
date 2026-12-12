#!/usr/bin/env python3
"""第 57 輪：大盤風險狀態（四個條件同時成立幾個）能不能分出之後比較危險的時候；據此調持股有沒有比較好。
擁有者 2026-12-02 02:11「做..」（參考「大叔美股筆記」轉折檢查清單：指數站回 50／200 日線、VIX 回落、市場廣度、企業獲利；
文章的打勾門檻沒有回測，這輪用台股資料事先寫定門檻再測）。規則在看結果前寫定（REGISTERED_AT）。

用法：python3 -I tools/round57_market_risk_state_backtest.py <taiex_usd.csv> <報酬指數 url-probe 資料夾,...> <股價資料夾> <營收 revenue.csv.gz> <第 31 輪 score_history.csv> <輸出資料夾>

一、資料（不偷看：每個台股交易日 t 收盤後算狀態，持股從下一個交易日生效）
- 加權股價指數（價格）：taiex_usd.csv 的 taiex_close（算均線位置，和網站顯示的一樣）。
- 加權股價報酬指數（含股利，MFI94U）：算報酬與跌幅（同第 53、56 輪）。
- VIX：taiex_usd.csv 的 vixcls（FRED VIXCLS）。美國日期 d 的值，台股 d＋1 天（含）以後才用。
- 市場廣度：gate-probe 全部上市櫃股價（還原），每天「收盤高於自己 60 日線」的股票比例；只算當天有成交、收盤 ≥ 10 元、已有 60 筆以上歷史的股票。
- 全市場月營收年增（只列數字）：M 月營收在 M＋1 月 11 日起才算公布；同一批公司今年 ÷ 去年 − 1。

二、四個風險條件（事先寫定，門檻不另外挑）
1. 加權指數收盤 < 60 日線。
2. 加權指數收盤 < 240 日線（年線）。
3. VIX（最近可用一筆）> 25。
4. 站上 60 日線的股票 < 40%。
- 風險數＝成立的條件數（0～4）。四個裡有任一個缺值，那天不算（不補）。

三、描述（分 2006–2015、2016–最後；最後＝四種資料都有的最後一天）
- 依風險數分組：天數、之後 60 個交易日報酬指數平均報酬、之後 60 個交易日內最大跌幅 ≤ −10% 的機率。
- 主要比較「風險數 ≥ 3」對「風險數 ≤ 1」。

四、持股規則（每變動 1 成扣 0.02%，現金報酬 0；同第 33、53 輪）
- R3（主規則）：平常 65%；風險數 ≥ 3 → 45%。
- 只列數字：R2（≥ 2 → 45%）、R4（＝4 → 45%）、固定 65%、網站現行 D10（第 31 輪重建分數）。

五、事先寫定的判斷
- 描述「有區分力」：兩段都滿足「≥ 3 組的 60 日平均報酬比 ≤ 1 組低 2 個百分點以上」而且「≥ 3 組的 60 日內跌 10% 機率比 ≤ 1 組高」；
  任一段 ≥ 3 組少於 60 天 → 該段樣本不足，不判斷。
- 持股規則「支持」：兩段都滿足「R3 最大跌幅（絕對值）≤ 固定 65% 的 85%」而且「R3 年化報酬 ≥ 固定 65% − 0.5 個百分點」。
- 網站怎麼用：持股規則支持 → 大盤區顯示「大盤風險 低／中／高」並可提持股；只有描述有區分力 → 只顯示風險數與成立的條件，不改持股；都不成立 → 只放數字。
- 結果只寫進 gate-probe；網站要擁有者看過、同意後才改。
"""
import csv
import datetime as dt
import gzip
import json
import os
import statistics
import sys
from bisect import bisect_right
from collections import defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from round33_backtest import macro, simulate, weight_rules  # noqa: E402
from round53_macro_tail_backtest import load_return_index  # noqa: E402
from stock_signal_backtest import load  # noqa: E402

REGISTERED_AT = "2026-12-02 02:12 台北"
D = dt.date
SPLIT = D(2016, 1, 1)
H = 60


def load_csv_cols(path):
    price, vix = {}, []
    with open(path, newline="") as f:
        for r in csv.DictReader(f):
            d = D.fromisoformat(r["date"])
            if r.get("taiex_close"):
                price[d] = float(r["taiex_close"])
            if r.get("vixcls"):
                vix.append((d, float(r["vixcls"])))
    return price, sorted(vix)


def breadth_series(price_folder):
    series, _ = load(price_folder)
    above, total = defaultdict(int), defaultdict(int)
    for rows in series.values():
        if len(rows) < 61:
            continue
        ret = np.array([0.0 if r[2] is None else r[2] for r in rows]); ret[0] = 0.0
        adj = np.cumprod(1 + ret); cs = np.concatenate([[0.0], np.cumsum(adj)])
        for i in range(59, len(rows)):
            if rows[i][1] < 10:
                continue
            m = (cs[i + 1] - cs[i - 59]) / 60
            total[rows[i][0]] += 1
            above[rows[i][0]] += adj[i] > m
    return {d: above[d] / total[d] for d in total if total[d] >= 300}


def revenue_yoy(path):
    by = defaultdict(dict)
    with gzip.open(path, "rt", newline="") as f:
        for r in csv.DictReader(f):
            try:
                by[r["month"]][(r["market"], r["code"])] = float(r["revenue"])
            except ValueError:
                pass
    out = []
    for m in sorted(by):
        y = f"{int(m[:4]) - 1}{m[4:]}"
        common = [k for k in by[m] if by.get(y, {}).get(k, 0) > 0]
        if len(common) < 500:
            continue
        yy, mm = int(m[:4]), int(m[5:7])
        avail = D(yy + (mm == 12), mm % 12 + 1, 11)
        out.append((avail, m, sum(by[m][k] for k in common) / sum(by[y][k] for k in common) - 1))
    return out


def main(taiex_csv, tri_folders, price_folder, revenue_path, score_csv, out):
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    price, vix = load_csv_cols(taiex_csv)
    tri = load_return_index(tri_folders)
    breadth = breadth_series(price_folder)
    rev = revenue_yoy(revenue_path)
    mdates, mma, _ = macro(score_csv)
    d10 = weight_rules(mdates, mma)["D10"]
    pdays = sorted(price); pv = [price[d] for d in pdays]; pidx = {d: i for i, d in enumerate(pdays)}
    vdates = [d + dt.timedelta(days=1) for d, _ in vix]
    rdates = [a for a, _, _ in rev]
    end = min(max(tri), max(breadth), mdates[-1], max(pdays))
    days = [d for d in sorted(tri) if d <= end and d in pidx]
    state = []
    for t in days:
        i = pidx[t]
        if i < 239:
            state.append(None); continue
        ma60 = sum(pv[i - 59:i + 1]) / 60; ma240 = sum(pv[i - 239:i + 1]) / 240
        k = bisect_right(vdates, t) - 1
        v = vix[k][1] if k >= 0 and (t - vix[k][0]).days <= 7 else None
        b = breadth.get(t)
        if v is None or b is None:
            state.append(None); continue
        c = [pv[i] < ma60, pv[i] < ma240, v > 25, b < 0.40]
        j = bisect_right(rdates, t) - 1
        state.append({"count": sum(c), "conds": c, "vix": v, "breadth": b, "rev": rev[j][2] if j >= 0 else None})
    raw_state = state
    original_timing = os.environ.get("ORIGINAL_TIMING") == "1"
    if not original_timing:
        # 2026-12-12 起預設（2026-12-05 外部審查後先做成選項）：第 i 天只用第 i−1 天的狀態，
        # 不再用第 i−1 天收盤算出的訊號、同一個收盤就調整持股；美股同日期的 VIX 也要台北隔天清晨才知道。
        # ORIGINAL_TIMING=1 只用來重現 2026-12-02 原始結果；STRICT_TIMING=1 仍可用，等同預設。
        state = [None] + state[:-1]
    tv = [tri[d] for d in days]; n = len(days)
    fwd = [tv[i + H] / tv[i] - 1 if i + H < n else None for i in range(n)]
    dd10 = [min(tv[i + 1:i + H + 1]) / tv[i] - 1 <= -0.10 if i + H < n else None for i in range(n)]
    summary = {"registeredAt": REGISTERED_AT, "timing": "same_close" if original_timing else "next_day", "first": days[0].isoformat(), "last": days[-1].isoformat(), "describe": {}, "rules": {}, "checks": {}}
    periods = (("2006-2015", D(1900, 1, 1), SPLIT), ("2016-", SPLIT, D(2100, 1, 1)))
    for pname, lo, hi in periods:
        groups = defaultdict(list)
        for i, d in enumerate(days):
            if lo <= d < hi and state[i] is not None and fwd[i] is not None:
                groups[state[i]["count"]].append(i)
        row = {}
        for key, sel in [(str(c), [c]) for c in range(5)] + [("le1", [0, 1]), ("ge3", [3, 4])]:
            idx = [i for c in sel for i in groups.get(c, [])]
            row[key] = {"days": len(idx), "fwd60": statistics.fmean(fwd[i] for i in idx) if idx else None,
                        "p_dd10": statistics.fmean(dd10[i] for i in idx) if idx else None,
                        "rev_yoy": statistics.fmean(state[i]["rev"] for i in idx if state[i]["rev"] is not None) if idx else None}
        summary["describe"][pname] = row
        g, l = row["ge3"], row["le1"]
        if g["days"] < 60 or not l["days"]:
            summary["checks"].setdefault("describe", {})[pname] = {"result": "insufficient", "ge3_days": g["days"]}
        else:
            summary["checks"].setdefault("describe", {})[pname] = {"fwd_gap": g["fwd60"] - l["fwd60"], "dd_gap": g["p_dd10"] - l["p_dd10"],
                                                                   "pass": g["fwd60"] <= l["fwd60"] - 0.02 and g["p_dd10"] > l["p_dd10"]}
    rets = [None] + [tv[i] / tv[i - 1] - 1 for i in range(1, n)]
    def rule(th, eq=False):
        return [0.65 if s is None else 0.45 if (s["count"] == th if eq else s["count"] >= th) else 0.65 for s in state]
    wd10 = [d10[bisect_right(mdates, d) - 1] if bisect_right(mdates, d) > 0 else 0.65 for d in days]
    rules = {"fixed65": [0.65] * n, "D10": wd10, "R3": rule(3), "R2": rule(2), "R4": rule(4, True)}
    for pname, lo, hi in periods:
        start = next(d for i, d in enumerate(days) if state[i] is not None and d >= lo)
        summary["rules"][pname] = {k: simulate(days, rets, w, max(start, lo), hi - dt.timedelta(days=1)) for k, w in rules.items()}
        f, r = summary["rules"][pname]["fixed65"], summary["rules"][pname]["R3"]
        summary["checks"].setdefault("rule", {})[pname] = {"mdd_ratio": abs(r["mdd"]) / abs(f["mdd"]), "cagr_diff": r["cagr"] - f["cagr"],
                                                           "pass": abs(r["mdd"]) <= 0.85 * abs(f["mdd"]) and r["cagr"] >= f["cagr"] - 0.005}
    dsc = summary["checks"]["describe"].values()
    summary["decision"] = {
        "describe": "insufficient_sample" if any(c.get("result") == "insufficient" for c in dsc) else "discriminates" if all(c["pass"] for c in dsc) else "does_not_discriminate",
        "rule_R3": "supported" if all(c["pass"] for c in summary["checks"]["rule"].values()) else "not_supported"}
    last = next(i for i in range(n - 1, -1, -1) if raw_state[i] is not None)   # 目前狀態：最後一天收盤算出的，不位移
    summary["latest"] = {"date": days[last].isoformat(), **{k: v for k, v in raw_state[last].items() if k != "conds"}, "conds": raw_state[last]["conds"]}
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print(json.dumps({"decision": summary["decision"], "checks": summary["checks"], "latest": summary["latest"]}, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main(*sys.argv[1:7])
