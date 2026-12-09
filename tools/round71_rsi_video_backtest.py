#!/usr/bin/env python3
"""第 71 輪：RSI 影片規則回測（CMoney 理財資優生短片，擁有者 2026-12-09 傳影片截圖並說「回測這個指標」，之後說「當作紀錄」）。
判斷標準在跑之前寫在 scratchpad 的同一份程式裡；這一輪沒有先 commit、push 再跑（跑完才存進 gate-probe），報告要寫明。

用法：python3 -I tools/round71_rsi_video_backtest.py <股價資料夾> <營收 revenue.csv.gz> <輸出資料夾>

影片說法：RSI 5 日跌破 10（大跌時）→ 可以進去買；RSI 5 日、10 日都 90 幾以上、在上面打混 → 手上有的先賣、沒有的不要再進去。

資料：gate-probe 的上市櫃全部 4 碼普通股（含下市），還原除權息價（沿用 stock_signal_backtest.load）。
RSI：Wilder 平滑，期數 5 與 10，用還原價。合格：收盤 ≥ 10、前 20 日均額 ≥ 1,000 萬、120 筆以上歷史。
分 2006–2015、2016–最後兩段。

A 買進訊號：RSI5 由 ≥10 變成 <10 的當天收盤買。看之後 5、20、60 個交易日報酬與「超額」（減同一天所有合格股的平均）。
  判斷：兩段 20 日超額平均 > +0.5 個百分點，且 20 日超額勝率 > 50% → 支持。
B 賣出訊號：RSI5、RSI10 同時 > 90 的第一天（前一天不同時 > 90）。
  判斷：兩段 20 日超額平均 < −0.5 個百分點 → 支持「先賣／不要進」。
C 套到網站進場三條件（同第 50 輪，每 5 個交易日檢查、跌破 20 日線出場、最長 60 日、扣 0.585%）：
  進場當天 RSI5、RSI10 都 > 90 的那些 vs 其他。
  判斷：兩段「>90 組」每筆平均都比其他低 ≥ 0.5 個百分點 → 支持「不要再進去」。
D 持有中出場：基準＝跌破 20 日線；變化＝RSI5、RSI10 都 > 90 也出場（先到者）。
  判斷：兩段每筆平均 ≥ 基準 + 0.1 個百分點且每天平均 ≥ 基準 → 支持。
結果只寫進 gate-probe；網站規則不改。
"""
import datetime as dt
import json
import math
import sys
from bisect import bisect_right
from collections import defaultdict
from pathlib import Path

import numpy as np

REPO = Path(__file__).parent
sys.path.insert(0, str(REPO))
from round33_backtest import revenue_index  # noqa: E402
from stock_signal_backtest import load, signals  # noqa: E402

D = dt.date
COST = 0.00585
SPLIT = D(2016, 1, 1)
H = (5, 20, 60)


def wilder(adj, p):
    n = len(adj); out = np.full(n, np.nan)
    if n <= p:
        return out
    d = np.diff(adj)
    g = np.maximum(d, 0); l = np.maximum(-d, 0)
    ag, al = g[:p].mean(), l[:p].mean()
    for i in range(p, n):
        if i > p:
            ag = (ag * (p - 1) + g[i - 1]) / p; al = (al * (p - 1) + l[i - 1]) / p
        out[i] = 100.0 if al == 0 else 100 - 100 / (1 + ag / al)
    return out


def main(price_folder, revenue_path, out):
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    series, _ = load(price_folder)
    rev = revenue_index(revenue_path)
    cal = sorted({d for rows in series.values() for d, *_ in rows})
    last = cal[-1]
    eval_days = set(cal[::5])
    msum = {h: defaultdict(float) for h in H}; mcnt = {h: defaultdict(int) for h in H}
    buy, sell = [], []          # (date, {h: ret})
    c_trades = {"hot": [], "rest": []}
    d_trades = {"base": [], "rsi_exit": []}
    for (market, code), rows in series.items():
        if len(rows) < 130:
            continue
        dates, close, adj, score, tech, _r14, val20 = signals(rows)
        n = len(rows)
        r5, r10 = wilder(adj, 5), wilder(adj, 10)
        hot = (r5 > 90) & (r10 > 90)
        cs = np.concatenate([[0.0], np.cumsum(adj)])
        ma = lambda k, i: (cs[i + 1] - cs[i + 1 - k]) / k  # noqa: E731
        ok = np.zeros(n, bool)
        ok[120:] = (close[120:] >= 10) & (val20[120:] >= 1e7)
        for i in range(120, n - 1):
            if not ok[i]:
                continue
            fr = {h: adj[min(i + h, n - 1)] / adj[i] - 1 for h in H if i + h < n or dates[-1] < last}
            # 下市股：到最後一筆；仍上市但未滿 h 天：不計
            for h, v in fr.items():
                msum[h][dates[i]] += v; mcnt[h][dates[i]] += 1
            if r5[i] < 10 and not (r5[i - 1] < 10):
                buy.append((dates[i], fr))
            if hot[i] and not hot[i - 1]:
                sell.append((dates[i], fr))
        # C、D：網站進場三條件
        rv = rev.get((market, code), []); rvd = [x[0] for x in rv]
        entries = []
        for i in range(120, n - 1):
            d = dates[i]
            if d not in eval_days or d > last - dt.timedelta(days=95) or not ok[i]:
                continue
            if math.isnan(score[i]) or math.isnan(tech[i]):
                continue
            m5, m10, m20, m120 = ma(5, i), ma(10, i), ma(20, i), ma(120, i)
            j = bisect_right(rvd, d) - 1
            if (tech[i] == 0 and score[i] >= 3 and j >= 0 and (d - rv[j][0]).days <= 75 and rv[j][1] > 10
                    and m5 > m20 and m10 > m20 and m5 > m120 and m10 > m120):
                entries.append(i)
        for rule in ("base", "rsi_exit", "c"):
            free = -1
            for i in entries:
                if i <= free:
                    continue
                ex = None
                for k in range(i + 1, min(i + 60, n - 1) + 1):
                    if adj[k] < ma(20, k) or (rule == "rsi_exit" and hot[k]):
                        ex = k; break
                if ex is None:
                    ex = min(i + 60, n - 1)
                t = (dates[i], adj[ex] / adj[i] - 1 - COST, ex - i)
                if rule == "c":
                    c_trades["hot" if hot[i] else "rest"].append(t)
                else:
                    d_trades[rule].append(t)
                free = ex

    def ev(lst, pf):
        o = {}
        for h in H:
            xs = [(fr[h], fr[h] - msum[h][d] / mcnt[h][d]) for d, fr in lst if pf(d) and h in fr and mcnt[h][d]]
            if not xs:
                continue
            a = np.array(xs)
            o[h] = {"n": len(a), "mean": float(a[:, 0].mean()), "median": float(np.median(a[:, 0])),
                    "excess": float(a[:, 1].mean()), "win": float((a[:, 1] > 0).mean()), "p5": float(np.percentile(a[:, 0], 5))}
        return o

    def tr(lst, pf):
        x = [t for t in lst if pf(t[0])]
        if not x:
            return None
        r = np.array([t[1] for t in x]); dd = np.array([t[2] for t in x])
        return {"n": len(x), "mean": float(r.mean()), "median": float(np.median(r)), "loss10": float((r < -0.1).mean()),
                "days": float(dd.mean()), "per_day": float(r.mean() / dd.mean())}

    parts = {"2006-2015": lambda d: d < SPLIT, "2016-": lambda d: d >= SPLIT, "all": lambda d: True}
    S = {p: {"A_buy": ev(buy, f), "B_sell": ev(sell, f),
             "C": {k: tr(v, f) for k, v in c_trades.items()}, "D": {k: tr(v, f) for k, v in d_trades.items()}} for p, f in parts.items()}
    two = ("2006-2015", "2016-")
    dec = {
        "A": all(S[p]["A_buy"][20]["excess"] > 0.005 and S[p]["A_buy"][20]["win"] > 0.5 for p in two),
        "B": all(S[p]["B_sell"][20]["excess"] < -0.005 for p in two),
        "C": all(S[p]["C"]["hot"] and S[p]["C"]["hot"]["mean"] <= S[p]["C"]["rest"]["mean"] - 0.005 for p in two),
        "D": all(S[p]["D"]["rsi_exit"]["mean"] >= S[p]["D"]["base"]["mean"] + 0.001
                 and S[p]["D"]["rsi_exit"]["per_day"] >= S[p]["D"]["base"]["per_day"] for p in two),
    }
    S["decision"] = {k: "supported" if v else "not_supported" for k, v in dec.items()}
    S["last_date"] = str(last)
    (out / "summary.json").write_text(json.dumps(S, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(S, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main(*sys.argv[1:4])
