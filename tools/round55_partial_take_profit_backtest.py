#!/usr/bin/env python3
"""第 55 輪：分批停利「漲 30% 賣原始股數三成、翻倍再賣原始股數一半、留兩成」有沒有比較好。
擁有者 2026-12-01 21:41「繼續支持」（參考「大叔美股筆記」2026-11 文章；作者自己註明 30%／100% 是個人經驗門檻，不是歷史驗證的最佳比例）。
規則在看結果前寫定（REGISTERED_AT）。

用法：python3 -I tools/round55_partial_take_profit_backtest.py <股價資料夾> <營收 revenue.csv.gz> <輸出資料夾>

一、進場（同第 50、51 輪）
- 每 5 個交易日檢查；合格（121 筆以上歷史、收盤 ≥ 10、前 20 日均額 ≥ 1,000 萬）且符合網站進場三條件 → 當天收盤買進。上市＋上櫃，還原價（含股利）。
- 同一檔同一個做法持有中不重複進場。成本：一買一賣合計 0.585%，分批賣出按賣出比例攤（總成本相同）。

二、四種做法（最長都抱 500 個交易日，到期收盤全部賣）
- S20（網站現行）：收盤跌破 20 日線就全部賣。
- H（一直抱，論點失效才賣）：網站「三問」技術題不過（收盤連續超過 5 天在 60 日線下且 60 日線下彎）才全部賣。
- P（分批停利＋H）：收盤第一次 ≥ 進場價 × 1.30 → 賣原始股數 30%；第一次 ≥ 進場價 × 2.00 → 再賣原始股數 50%；
  剩下的（沒到門檻前是全部）照 H 的規則賣。門檻用收盤判斷、當天收盤賣（不偷看）。
- P20（分批停利＋20 日線）：同 P，但剩下的照 S20 賣。只列數字。

三、樣本與指標
- 主樣本：進場日之後還有 500 個交易日資料的（大約 2024-10 以前進場）；之後進場的只列數字（用最後一天收盤計）。
- 分 2006–2015、2016–（依進場日）。
- 每筆：總報酬（各批賣出的報酬按股數比例加總，已扣成本）、持有天數（最後一批賣出）。
- 指標：筆數、平均、中位數、最差 5%、最好 5%、虧損超過 10% 的比例、平均持有天數、
  「曾經漲到 +30%、最後總報酬卻低於 +10%」的比例（回吐比例；分母是曾經到 +30% 的筆數）。

四、事先寫定的判斷（主比較 P 對 H，因為文章問的是「分批停利 vs 完全不賣」）
- 兩段都 P 平均 ≥ H 平均 → 支持（賺得不比較少、回吐又少）。
- 否則，兩段都 P 平均 ≥ H 平均 − 2.0 個百分點，而且回吐比例 P < H → 取捨：少賺一點換少回吐；網站只列數字，讓擁有者自己選。
- 其他 → 不支持。
- S20 對 H、P20 只列數字。結果只寫進 gate-probe；網站要擁有者看過、同意後才改。
"""
import datetime as dt
import json
import math
import sys
from bisect import bisect_right
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from round33_backtest import revenue_index  # noqa: E402
from stock_signal_backtest import load, signals  # noqa: E402

REGISTERED_AT = "2026-12-01 21:43 台北"
D = dt.date
COST = 0.00585
MAX_HOLD = 500
SPLIT = D(2016, 1, 1)


def simulate(adj, ma20, tech, entries, n, rule):
    """回傳 [(進場 i, 總報酬, 持有天數, 曾到 +30%, 主樣本)]。"""
    out, free_from = [], -1
    for i in entries:
        if i <= free_from:
            continue
        left, realized, sold30, sold100, touched30 = 1.0, 0.0, False, False, False
        last = min(i + MAX_HOLD, n - 1)
        exit_i = last
        for k in range(i + 1, last + 1):
            r = adj[k] / adj[i]
            if r >= 1.30:
                touched30 = True
            if rule in ("P", "P20"):
                if not sold30 and r >= 1.30:
                    realized += 0.30 * (r - 1); left -= 0.30; sold30 = True
                if not sold100 and r >= 2.00:
                    realized += 0.50 * (r - 1); left -= 0.50; sold100 = True
            stop = adj[k] < ma20[k] if rule in ("S20", "P20") else tech[k] == 1
            if stop:
                exit_i = k
                break
        realized += left * (adj[exit_i] / adj[i] - 1)
        out.append((i, realized - COST, exit_i - i, touched30, i + MAX_HOLD <= n - 1))
        free_from = exit_i
    return out


def report(rows):
    if not rows:
        return None
    r = np.array([t[1] for t in rows]); d = np.array([t[2] for t in rows]); touched = [t for t in rows if t[3]]
    return {"n": len(rows), "mean": float(r.mean()), "median": float(np.median(r)), "p5": float(np.percentile(r, 5)), "p95": float(np.percentile(r, 95)),
            "loss10": float((r < -0.10).mean()), "days": float(d.mean()), "touched30": len(touched),
            "giveback": float(np.mean([t[1] < 0.10 for t in touched])) if touched else None}


def main(price_folder, revenue_path, out):
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    series, _ = load(price_folder)
    rev = revenue_index(revenue_path)
    cal = sorted({d for rows in series.values() for d, *_ in rows})
    eval_days = set(cal[::5])
    trades = {k: [] for k in ("S20", "H", "P", "P20")}
    for (market, code), rows in series.items():
        if len(rows) < 130:
            continue
        dates, close, adj, score, tech, rsi, val20 = signals(rows)
        n = len(rows)
        cs = np.concatenate([[0.0], np.cumsum(adj)])
        ma = lambda k, i: (cs[i + 1] - cs[i + 1 - k]) / k  # noqa: E731
        ma20 = np.array([ma(20, i) if i >= 19 else np.nan for i in range(n)])
        rv = rev.get((market, code), [])
        rvd = [x[0] for x in rv]
        entries = []
        for i in range(120, n - 1):
            d = dates[i]
            if d not in eval_days or close[i] < 10 or val20[i] < 1e7 or math.isnan(score[i]) or math.isnan(tech[i]):
                continue
            m5, m10, m20, m120 = ma(5, i), ma(10, i), ma(20, i), ma(120, i)
            j = bisect_right(rvd, d) - 1
            if (tech[i] == 0 and score[i] >= 3 and j >= 0 and (d - rv[j][0]).days <= 75 and rv[j][1] > 10
                    and m5 > m20 and m10 > m20 and m5 > m120 and m10 > m120):
                entries.append(i)
        for rule in trades:
            trades[rule].extend((dates[t[0]],) + t[1:] for t in simulate(adj, ma20, tech, entries, n, rule))
    summary = {"registeredAt": REGISTERED_AT, "parts": {}}
    # 每筆＝(進場日, 總報酬, 持有天數, 曾到 +30%, 主樣本)。2026-12-01 21:46 修正：原本誤用 t[5]（不存在），第一次執行在算任何結果前就中斷。
    for pname, pf in (("2006-2015", lambda t: t[0] < SPLIT and t[4]), ("2016-", lambda t: t[0] >= SPLIT and t[4]),
                      ("all_main", lambda t: t[4]), ("late_unfinished", lambda t: not t[4])):
        summary["parts"][pname] = {k: report([t for t in v if pf(t)]) for k, v in trades.items()}
    checks = {}
    for pname in ("2006-2015", "2016-"):
        p, h = summary["parts"][pname]["P"], summary["parts"][pname]["H"]
        checks[pname] = {"mean_P": p["mean"], "mean_H": h["mean"], "diff": p["mean"] - h["mean"], "giveback_P": p["giveback"], "giveback_H": h["giveback"],
                         "better": p["mean"] >= h["mean"], "tradeoff": p["mean"] >= h["mean"] - 0.02 and (p["giveback"] or 0) < (h["giveback"] or 0)}
    summary["checks"] = checks
    summary["decision"] = "supported" if all(c["better"] for c in checks.values()) else "tradeoff" if all(c["better"] or c["tradeoff"] for c in checks.values()) else "not_supported"
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"decision": summary["decision"], "checks": checks}, ensure_ascii=False))


if __name__ == "__main__":
    main(*sys.argv[1:4])
