#!/usr/bin/env python3
"""第 65 輪：資金正在撤出的族群（成交比重掉最多），之後 10 天是不是比較弱？——「避開資金流出的族群」有沒有用。
擁有者 2026-12-02 20:12「3個都做」（第 64 輪後提的三件事之一）。規則在看結果前寫定（REGISTERED_AT）。

注意：這個題目是第 64 輪「只列數字」那一行看到的線索（10 天的前 3 名 − 後 3 名贏 58～59%），用的是同一批資料，
所以就算通過也只是「同一批資料裡站得住」，不是新資料的證明。另外從現在起每天記錄訊號（exports/fund-flow/signal-log.csv），之後用新資料再檢查。

用法：python3 -I tools/round65_money_outflow_groups_backtest.py <股價資料夾> <TaiwanStockInfo 所在的 url-probe 資料夾> <輸出資料夾>

一、定義（和第 64 輪相同）
- 上市＋上櫃普通股，族群照 FinMind 產業分類（至少 8 檔），族群、大盤都等權；成交比重＝族群成交金額 ÷ 全市場。
- 資金流出＝最近 5 天成交比重 ÷ 前 60 天成交比重 − 1，最低的 3 個族群（第 64 輪的「後 3 名」）。
- 訊號日 t 收盤算好，t+1 收盤進場，之後 h 個交易日的族群報酬 − 大盤報酬。每 h 天檢查一次（不重疊）。分 2007-07～2015、2016～2026-10。

二、事先寫定的判斷（主要 h＝10）
- 兩段都「後 3 名族群平均比大盤弱（< 0）而且比大盤弱的次數 ≥ 55%」→ 支持；只有一段 → 部分支持；都沒有 → 不支持。
- 只列數字：h＝5；「量縮價跌」（最近 5 天比大盤弱的族群裡，流出最多的 3 個）；大盤扣掉這 3 個族群後的等權報酬比大盤多多少。

三、網站怎麼用（事先寫定）
- 支持 → 資金流向區列「資金流出最多的族群」，附歷史上之後 10 天比大盤弱多少、弱的比例，並註明是同一批資料、還在用新資料追蹤。
- 部分支持或不支持 → 只列名稱和成交比重變化，不附「之後會比較弱」的說法。
"""
import datetime as dt
import json
import os
import statistics
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from round64_mainstream_money_short_term_backtest import PERIODS, industries  # noqa: E402
from stock_signal_backtest import load  # noqa: E402

REGISTERED_AT = "2026-12-02 20:14 台北"
D = dt.date


def nmean(a):
    v = a[~np.isnan(a)]
    return float(v.mean()) if len(v) else None


def diff(a, b):
    return None if a is None or b is None else a - b


def main(price_folder, info_folder, out):
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    ind = industries(info_folder)
    series, _ = load(price_folder)
    codes = sorted({c for (m, c) in series if len(c) == 4 and c[0] in "123456789" and c in ind})
    days = sorted({r[0] for (m, c), rows in series.items() if c in ind for r in rows if r[0] >= D(2007, 7, 2)})
    di = {d: i for i, d in enumerate(days)}; ci = {c: j for j, c in enumerate(codes)}
    T, N = len(days), len(codes)
    R = np.full((T, N), np.nan); V = np.zeros((T, N))
    for (m, c), rows in series.items():
        if c not in ci:
            continue
        j = ci[c]
        for d, close, ret, value in rows:
            i = di.get(d)
            if i is None:
                continue
            if ret is not None:
                R[i, j] = ret
            V[i, j] = value
    groups = sorted({ind[c] for c in codes}); gi = {g: k for k, g in enumerate(groups)}
    member = np.zeros((N, len(groups)))
    for c in codes:
        member[ci[c], gi[ind[c]]] = 1.0
    valid = ~np.isnan(R); R0 = np.where(valid, R, 0.0)
    cnt = valid.astype(float) @ member
    gret = np.where(cnt >= 8, (R0 @ member) / np.maximum(cnt, 1), np.nan)
    gsum = R0 @ member
    mret = np.nanmean(R, axis=1)
    gval = V @ member; tval = V.sum(axis=1)

    def cum(x, a, b):
        return np.prod(1 + x[a + 1:b + 1], axis=0) - 1

    res = {}
    for h in (10, 5):
        rows = []
        for t in range(65, T - h - 1, h):
            s5 = gval[t - 4:t + 1].sum(0) / tval[t - 4:t + 1].sum()
            s60 = gval[t - 64:t - 4].sum(0) / tval[t - 64:t - 4].sum()
            rel5 = cum(gret, t - 5, t) - cum(mret, t - 5, t)
            ok = (cnt[t - 4:t + 1].min(0) >= 8) & (s60 > 0) & ~np.isnan(rel5)
            fwd = cum(gret, t + 1, t + 1 + h) - cum(mret, t + 1, t + 1 + h)
            # 2026-12-12 起預設（2026-12-05 外部審查後先做成選項）：先用訊號當時就知道的資料排名，之後報酬缺值的才在算平均時拿掉（原本排名前就先拿掉）。
            # ORIGINAL_TIMING=1 只用來重現 2026-12-02 原始結果；STRICT_TIMING=1 仍可用，等同預設。
            idx = np.where(ok & ~np.isnan(fwd) if os.environ.get("ORIGINAL_TIMING") == "1" else ok)[0]
            if len(idx) < 15:
                continue
            s1 = s5 / np.where(s60 > 0, s60, 1) - 1
            bot = idx[np.argsort(s1[idx])][:3]
            neg = idx[rel5[idx] < 0]; bot2 = neg[np.argsort(s1[neg])][:3]
            # 大盤扣掉這 3 個族群（等權，逐日）
            keep = np.ones(len(groups), bool); keep[bot] = False
            seg = slice(t + 2, t + 2 + h)
            ex_daily = (gsum[seg][:, keep].sum(1)) / np.maximum(cnt[seg][:, keep].sum(1), 1)
            ex = float(np.prod(1 + ex_daily) - 1 - (np.prod(1 + mret[seg]) - 1))
            if nmean(fwd[bot]) is None:
                continue
            rows.append({"t": days[t], "bot": nmean(fwd[bot]), "bot2": nmean(fwd[bot2]) if len(bot2) == 3 else None, "ex": ex})
        for pname, lo, hi in PERIODS:
            sel = [r for r in rows if lo <= r["t"] < hi]; st = {"n": len(sel)}
            for k in ("bot", "bot2", "ex"):
                v = [r[k] for r in sel if r[k] is not None]
                st[k] = {"mean": statistics.fmean(v) if v else None, "weak": sum(1 for x in v if x < 0) / len(v) if v else None,
                         "better": sum(1 for x in v if x > 0) / len(v) if v else None, "n": len(v)}
            res.setdefault(f"h{h}", {})[pname] = st
    ok = [res["h10"][p]["bot"]["mean"] < 0 and res["h10"][p]["bot"]["weak"] >= 0.55 for p, _, _ in PERIODS]
    dec = "supported" if all(ok) else "partial" if any(ok) else "not_supported"
    summary = {"registeredAt": REGISTERED_AT, "first": days[0].isoformat(), "last": days[-1].isoformat(), "results": res, "decision": dec,
               "caveat": "同一批資料（第 64 輪看到的線索），不是新資料的證明"}
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"decision": dec, "results": res}, ensure_ascii=False))


if __name__ == "__main__":
    main(*sys.argv[1:4])
