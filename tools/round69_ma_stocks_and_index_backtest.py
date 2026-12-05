#!/usr/bin/env python3
"""第 69 輪：均線實際用在個股上、以及大盤「20 週＋連續 2 週確認」正式驗證。
擁有者 2026-12-05 23:45「實際帶入個股測試 還有大盤」。規則在看結果前寫定（REGISTERED_AT）。

用法：python3 -I tools/round69_ma_stocks_and_index_backtest.py <股價資料夾> <加權指數資料夾> <報酬指數資料夾,...> <美股資料夾> <輸出資料夾>

共同做法（同第 67、68 輪）：收盤後才知道、下一個交易日收盤才換；在均線下方拿現金（報酬 0）；每次換扣 0.2%。
規則（7 種）：20 週、60 週、100 週、20 日、60 日、100 日、20 週＋連續 2 週確認（連續兩週都在同一邊才換）。
週線＝每週最後一個交易日的收盤。

一、A 大盤：「20 週＋連續 2 週確認」
- 第 68 輪只列數字時看到它最好，所以加權指數是「同一批資料」；另外用沒看過的美股 SPY、QQQ（還原收盤，含股利）當新資料檢查。
- 「值得用」＝兩段（2006–2015、2016–2026-11）都「最大跌幅 ≤ 一直持有的 2/3」而且「年化報酬不比一直持有少超過 1 個百分點」。
- 判斷：加權指數和 SPY 都值得用 → 支持；只有加權指數 → 只在同一批資料成立（不支持）；都不 → 不支持。QQQ 只列數字。

二、B 個股（上市＋上櫃普通股）
- 價格用還原報酬接成的指數（除權息不會造成假跌破），均線和報酬都用它。股價到 2026-10-22。
- 每檔分兩段（2007-07～2015、2016～2026-10）各自比，那段要有 3 年以上資料、每天成交金額中位數 ≥ 2,000 萬（用整段資料篩，兩邊同一批股票，不影響比較）。
- 每檔每段：照著做 vs 一直持有的年化報酬、最大跌幅。
- B1「值得用」：兩段都有一半以上的股票「最大跌幅 ≤ 一直持有的 2/3 而且年化不少於一直持有 1 個百分點以上」。
- B2「哪條最好」：兩段的「年化 ÷ 最大跌幅（絕對值）比一直持有多多少」的中位數，排名平均最前面的。
- B3 風險分辨力：每檔每週最後一天看在上方／下方，之後 13 週內再跌兩成（個股波動大，用兩成）的機率；全部股票合在一起算，下方 ÷ 上方。

三、網站怎麼用（事先寫定）
- A 支持 → 大盤數字區列「20 週均線＋連續 2 週」的目前狀態和歷史數字；不支持 → 只列數值和距離。
- B1 有值得用的 → 個股報告可以列那條均線的位置（仍不改評級、Gate、進出場判斷）；沒有 → 只列數值，不說多空。
- 結果只寫進 gate-probe；網站要擁有者看過、同意後才改。
"""
import datetime as dt
import json
import statistics
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from round53_macro_tail_backtest import load_return_index  # noqa: E402
from round61_us_sector_tw_group_backtest import load_tw, load_us  # noqa: E402
from stock_signal_backtest import load  # noqa: E402

REGISTERED_AT = "2026-12-05 23:46 台北"
D = dt.date
COST = 0.002
RULES = [("20週", "w", 20, False), ("60週", "w", 60, False), ("100週", "w", 100, False), ("20日", "d", 20, False), ("60日", "d", 60, False), ("100日", "d", 100, False), ("20週＋2週確認", "w", 20, True)]


def positions(dates, sig_px, unit, n, confirm):
    """dates：交易日；sig_px：同長度的價格（算均線用）。回傳第 i 天報酬（i−1→i）的部位陣列（nan＝還沒有訊號）。"""
    T = len(dates); px = np.asarray(sig_px, float)
    if unit == "d":
        idx = np.arange(T)
    else:
        wk = np.array([d.isocalendar()[0] * 100 + d.isocalendar()[1] for d in dates])
        idx = np.where(np.r_[wk[1:] != wk[:-1], True])[0]  # 每週最後一個交易日
    p = px[idx]; ok = ~np.isnan(p); L = len(idx)
    state = np.full(L, np.nan)
    if L >= n:
        c = np.cumsum(np.where(ok, p, 0.0)); k = np.cumsum(ok)
        c_prev = np.r_[np.zeros(n), c[:-n]]; k_prev = np.r_[np.zeros(n), k[:-n]]
        ma = (c - c_prev) / n
        valid = ((k - k_prev) == n) & ok & (np.arange(L) >= n - 1)
        state = np.where(valid, (p > ma).astype(float), np.nan)
    if confirm:
        cur = np.nan; out = np.full(L, np.nan)
        for j in range(L):
            if j >= 1 and not np.isnan(state[j]) and state[j] == state[j - 1]:
                cur = state[j]
            out[j] = cur
        state = out
    # 訊號在 idx[j] 收盤後才知道，idx[j]+1 收盤才換 → 影響 idx[j]+2 起的報酬
    arr = np.full(T, np.nan); e = idx + 2; m = (e < T) & ~np.isnan(state); arr[e[m]] = state[m]
    has = ~np.isnan(arr); ix = np.where(has, np.arange(T), -1); ix = np.maximum.accumulate(ix)
    pos = np.where(ix >= 0, arr[np.maximum(ix, 0)], np.nan)
    return pos, idx, state


def perf(ret, pos, mask):
    """ret：每天報酬；pos：部位；mask：要算的日子。回傳年化、最大跌幅（照著做、一直持有）。"""
    m = mask & ~np.isnan(pos) & ~np.isnan(ret)
    if m.sum() < 250 * 3:
        return None
    r = ret[m]; p = pos[m]
    sw = np.r_[0, np.abs(np.diff(p))]
    s = p * r - sw * COST
    def stats(x):
        v = np.cumprod(1 + x); yrs = len(x) / 250
        return float(v[-1] ** (1 / yrs) - 1), float((v / np.maximum.accumulate(v) - 1).min())
    sc, sm = stats(s); hc, hm = stats(r)
    return {"cagr": sc, "mdd": sm, "holdCagr": hc, "holdMdd": hm, "switchesPerYear": float(sw.sum() / (len(r) / 250)), "inMarket": float(p.mean())}


def worth(x):
    return x["mdd"] / x["holdMdd"] <= 2 / 3 and x["cagr"] - x["holdCagr"] >= -0.01 if x["holdMdd"] < 0 else False


def calmar_gain(x):
    return x["cagr"] / abs(x["mdd"]) - x["holdCagr"] / abs(x["holdMdd"]) if x["mdd"] < 0 and x["holdMdd"] < 0 else None


def main(price_folder, px_folder, tri_folders, us_folder, out):
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    summary = {"registeredAt": REGISTERED_AT, "A": {}, "B": {}, "decision": {}}
    # A 大盤
    tw = load_tw(px_folder)["TAIEX"]; tri = load_return_index(tri_folders); us = load_us(us_folder)
    days = sorted(d for d in tri if d >= D(2005, 6, 1))
    idx_series = {"TAIEX": (days, [tw.get(d, np.nan) for d in days], [tri[d] for d in days])}
    for sym in ("SPY", "QQQ"):
        ds = sorted(d for d in us[sym] if d >= D(2004, 1, 1)); v = [us[sym][d] for d in ds]
        idx_series[sym] = (ds, v, v)
    periodsA = (("2006-2015", D(2006, 1, 1), D(2016, 1, 1)), ("2016-", D(2016, 1, 1), D(2100, 1, 1)))
    for sym, (ds, sigp, tv) in idx_series.items():
        tv = np.asarray(tv, float); ret = np.r_[np.nan, tv[1:] / tv[:-1] - 1]
        for name, unit, n, conf in RULES:
            pos, _, _ = positions(ds, sigp, unit, n, conf)
            for pname, lo, hi in periodsA:
                mask = np.array([lo <= d < hi for d in ds])
                summary["A"].setdefault(sym, {}).setdefault(name, {})[pname] = perf(ret, pos, mask)
    wA = {sym: all(worth(summary["A"][sym]["20週＋2週確認"][p]) for p, _, _ in periodsA) for sym in idx_series}
    summary["decision"]["A"] = "supported" if wA["TAIEX"] and wA["SPY"] else "in_sample_only" if wA["TAIEX"] else "not_supported"
    summary["decision"]["A_detail"] = wA
    # B 個股
    series, _ = load(price_folder)
    periodsB = (("2007-2015", D(2007, 7, 1), D(2016, 1, 1)), ("2016-", D(2016, 1, 1), D(2100, 1, 1)))
    per_rule = {name: {p: [] for p, _, _ in periodsB} for name, *_ in RULES}
    risk = {p: {"above": [0, 0], "below": [0, 0]} for p, _, _ in periodsB}
    n_stocks = 0
    for (mkt, code), rows in series.items():
        if not (len(code) == 4 and code[0] in "123456789") or len(rows) < 750:
            continue
        ds = [r[0] for r in rows]; rr = np.array([np.nan if r[2] is None else r[2] for r in rows], float)
        val = np.array([r[3] or 0 for r in rows], float)
        adj = np.cumprod(np.where(np.isnan(rr), 0.0, rr) + 1)   # 還原報酬接成的價格（缺值那天當 0）
        adj_sig = np.where(np.isnan(rr), np.nan, adj)
        masks = {}
        for pname, lo, hi in periodsB:
            m = np.array([lo <= d < hi for d in ds])
            if m.sum() >= 750 and np.median(val[m]) >= 2e7:
                masks[pname] = m
        if not masks:
            continue
        n_stocks += 1
        for name, unit, n, conf in RULES:
            pos, idx, state = positions(ds, adj_sig, unit, n, conf)
            for pname, m in masks.items():
                x = perf(rr, pos, m)
                if x:
                    per_rule[name][pname].append(x)
            if name == "20週":
                for pname, m in masks.items():
                    for j, i in enumerate(idx):
                        if np.isnan(state[j]) or not m[i] or i + 66 >= len(ds):
                            continue
                        base = adj[i + 1]; dd = adj[i + 2:i + 67].min() / base - 1 <= -0.20
                        b = risk[pname]["above" if state[j] == 1 else "below"]; b[0] += int(dd); b[1] += 1
    summary["B"]["stocks"] = n_stocks
    gains = {}
    for name in per_rule:
        for pname, xs in per_rule[name].items():
            cg = [g for x in xs if (g := calmar_gain(x)) is not None]
            summary["B"].setdefault(name, {})[pname] = {
                "n": len(xs), "worthShare": statistics.fmean(1.0 if worth(x) else 0.0 for x in xs),
                "medianCagrDiff": statistics.median(x["cagr"] - x["holdCagr"] for x in xs),
                "medianMddRatio": statistics.median(x["mdd"] / x["holdMdd"] for x in xs if x["holdMdd"] < 0),
                "medianCalmarGain": statistics.median(cg), "calmarBetterShare": statistics.fmean(1.0 if g > 0 else 0.0 for g in cg),
                "medianSwitchesPerYear": statistics.median(x["switchesPerYear"] for x in xs)}
            gains.setdefault(name, []).append(statistics.median(cg))
    names = [r[0] for r in RULES]
    worthB = [n for n in names if all(summary["B"][n][p]["worthShare"] >= 0.5 for p, _, _ in periodsB)]
    rank = {n: [] for n in names}
    for k in range(len(periodsB)):
        for pos_, n in enumerate(sorted(names, key=lambda n: -gains[n][k])):
            rank[n].append(pos_ + 1)
    summary["B"]["ranking"] = sorted(({"name": n, "avgRank": statistics.fmean(rank[n])} for n in names), key=lambda x: x["avgRank"])
    summary["B"]["risk20pct"] = {p: {"below": v["below"][0] / v["below"][1], "above": v["above"][0] / v["above"][1], "ratio": (v["below"][0] / v["below"][1]) / (v["above"][0] / v["above"][1]),
                                     "weeks": v["below"][1] + v["above"][1]} for p, v in risk.items()}
    summary["decision"]["B1_worth"] = worthB
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print(json.dumps(summary["decision"], ensure_ascii=False), json.dumps(summary["B"]["ranking"], ensure_ascii=False))


if __name__ == "__main__":
    main(*sys.argv[1:6])
