#!/usr/bin/env python3
"""第 66 輪：法人（外資＋投信）買超的族群、個股，短線（之後 5 個交易日）有沒有比較強？
擁有者 2026-12-02 20:12「3個都做」（第 64 輪後提的三件事之一：補法人歷史、驗證法人短線）。規則在看結果前寫定（REGISTERED_AT）。

用法：python3 -I tools/round66_institutional_short_term_backtest.py <股價資料夾> <T86 資料夾> <TaiwanStockInfo 所在的 url-probe 資料夾> <輸出資料夾>

一、資料
- 證交所三大法人買賣超日報（T86）2012-05-02 起；只有上市普通股。外資含外資自營商。金額＝股數 × 當天收盤價。
- 股價：gate-probe 回測股價檔（還原報酬、成交金額），到 2026-10-22。族群同第 64、65 輪（FinMind 產業分類，至少 8 檔）。
- 分兩段：2012-05～2018、2019～2026-10。

二、三個主要問題（各自判斷；三個一起測，有「多測幾次總有一個過」的風險，報告會註明）
- A 族群：最近 5 天法人合計買超金額 ÷ 族群最近 5 天成交金額，最高的 3 個族群 → 之後 5 天族群報酬 − 大盤（上市普通股等權）。
- B 個股（法人合計）：最近 20 天平均每天成交金額 ≥ 0.5 億的股票裡，「最近 5 天法人合計買超 ÷ 最近 20 天平均每天成交金額」最高的 20 檔
  → 之後 5 天報酬 − 同一群股票的平均。
- C 個股（只看投信）：同 B，只用投信買超。
- 訊號日 t 收盤後（法人資料下午公布）算好，t+1 收盤進場，之後 5 個交易日。每 5 天檢查一次（不重疊）。
- 判斷：兩段都「平均 > 0 而且贏的次數 ≥ 55%」→ 支持；只有一段 → 部分支持；都沒有 → 不支持。

三、只列數字：只看外資的個股版；之後 10 天；法人賣最多的 20 檔、3 個族群。

四、網站怎麼用（事先寫定）
- 支持的那一項 → 資金流向區附上它的歷史數字（之後 5 天平均比大盤多多少、贏的比例），可以列出目前符合的族群或個股。
- 不支持 → 只列現在的買賣超，註明「跟進短線沒有優勢」。
- 結果只寫進 gate-probe；網站要擁有者看過、同意後才改。
"""
import csv
import datetime as dt
import gzip
import json
import os
import statistics
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from round64_mainstream_money_short_term_backtest import industries  # noqa: E402
from stock_signal_backtest import load  # noqa: E402

REGISTERED_AT = "2026-12-02 20:17 台北"
D = dt.date
PERIODS = (("2012-2018", D(2012, 1, 1), D(2019, 1, 1)), ("2019-", D(2019, 1, 1), D(2100, 1, 1)))


def load_t86(folder):
    out = {}
    for p in sorted(Path(folder).glob("t86-[0-9][0-9][0-9][0-9].csv.gz")):
        with gzip.open(p, "rt") as fh:
            for r in csv.DictReader(fh):
                out[(D.fromisoformat(r["date"]), r["code"])] = (int(r["foreign"]), int(r["trust"]))
    return out


def nmean(a):
    v = a[~np.isnan(a)]
    return float(v.mean()) if len(v) else None


def diff(a, b):
    return None if a is None or b is None else a - b


def main(price_folder, t86_folder, info_folder, out):
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    ind = industries(info_folder); t86 = load_t86(t86_folder)
    t86_days = sorted({d for d, _ in t86})
    series, _ = load(price_folder)
    codes = sorted({c for (m, c) in series if m == "twse" and len(c) == 4 and c[0] in "123456789"})
    last_px = max(r[0] for r in series[("twse", "2330")])
    all_days = [D.fromisoformat(r.split(",")[0]) for r in (Path(price_folder) / "twse-days.csv").read_text().splitlines()[1:] if r.endswith(",ok")]
    days = [d for d in all_days if t86_days[0] <= d <= last_px]   # 用交易日，不是有 T86 的日子；缺 T86 的日子讓那段不算
    has = np.array([d in set(t86_days) for d in days])
    di = {d: i for i, d in enumerate(days)}; ci = {c: j for j, c in enumerate(codes)}
    T, N = len(days), len(codes)
    R = np.full((T, N), np.nan); V = np.zeros((T, N)); C = np.zeros((T, N))
    for (m, c), rows in series.items():
        if m != "twse" or c not in ci:
            continue
        j = ci[c]
        for d, close, ret, value in rows:
            i = di.get(d)
            if i is None:
                continue
            if ret is not None:
                R[i, j] = ret
            V[i, j] = value; C[i, j] = close
    F = np.zeros((T, N)); Q = np.zeros((T, N))
    for (d, c), (f, q) in t86.items():
        i, j = di.get(d), ci.get(c)
        if i is not None and j is not None and C[i, j] > 0:
            F[i, j] = f * C[i, j]; Q[i, j] = q * C[i, j]
    groups = sorted({ind[c] for c in codes if c in ind}); gi = {g: k for k, g in enumerate(groups)}
    member = np.zeros((N, len(groups)))
    for c in codes:
        if c in ind:
            member[ci[c], gi[ind[c]]] = 1.0
    valid = ~np.isnan(R); R0 = np.where(valid, R, 0.0)
    cnt = valid.astype(float) @ member
    gret = np.where(cnt >= 8, (R0 @ member) / np.maximum(cnt, 1), np.nan)
    mret = np.nanmean(R, axis=1)
    gval = V @ member; gflow = (F + Q) @ member

    def cum(x, a, b):
        return np.prod(1 + x[a + 1:b + 1], axis=0) - 1

    res = {}
    for h in (5, 10):
        rows = []
        for t in range(25, T - h - 1, h):
            if not has[t - 4:t + 1].all():
                continue
            fwd_g = cum(gret, t + 1, t + 1 + h) - cum(mret, t + 1, t + 1 + h)
            g5v = gval[t - 4:t + 1].sum(0); g5f = gflow[t - 4:t + 1].sum(0)
            # 2026-12-12 起預設（2026-12-05 外部審查後先做成選項）：先用訊號當時就知道的資料排名，之後報酬缺值的才在算平均時拿掉（原本排名前就先拿掉）。
            # ORIGINAL_TIMING=1 只用來重現 2026-12-02 原始結果；STRICT_TIMING=1 仍可用，等同預設。
            strict = os.environ.get("ORIGINAL_TIMING") != "1"
            okg = (cnt[t - 4:t + 1].min(0) >= 8) & (g5v > 0) & (True if strict else ~np.isnan(fwd_g))
            row = {"t": days[t]}
            gidx = np.where(okg)[0]
            if len(gidx) >= 15:
                sc = g5f[gidx] / g5v[gidx]; o = gidx[np.argsort(-sc)]
                row["A"] = nmean(fwd_g[o[:3]]); row["A_sell"] = nmean(fwd_g[o[-3:]])
            avg20 = V[t - 19:t + 1].mean(0)
            fs = cum(R, t + 1, t + 1 + h)
            ok = (avg20 >= 0.5e8) & (True if strict else ~np.isnan(fs)) & (V[t - 19:t + 1] > 0).all(0)
            idx = np.where(ok)[0]
            if len(idx) >= 100:
                base = nmean(fs[idx])
                for key, flow in (("B", F + Q), ("C", Q), ("F", F)):
                    sc = flow[t - 4:t + 1, idx].sum(0) / avg20[idx]; o = idx[np.argsort(-sc)]
                    row[key] = diff(nmean(fs[o[:20]]), base); row[key + "_sell"] = diff(nmean(fs[o[-20:]]), base)
            rows.append(row)
        for pname, lo, hi in PERIODS:
            sel = [r for r in rows if lo <= r["t"] < hi]; st = {}
            for k in ("A", "A_sell", "B", "B_sell", "C", "C_sell", "F", "F_sell"):
                v = [r[k] for r in sel if r.get(k) is not None]
                st[k] = {"n": len(v), "mean": statistics.fmean(v) if v else None, "hit": sum(1 for x in v if x > 0) / len(v) if v else None}
            res.setdefault(f"h{h}", {})[pname] = st
    dec = {}
    for k in ("A", "B", "C"):
        ok = [res["h5"][p][k]["n"] >= 50 and res["h5"][p][k]["mean"] > 0 and res["h5"][p][k]["hit"] >= 0.55 for p, _, _ in PERIODS]
        dec[k] = "supported" if all(ok) else "partial" if any(ok) else "not_supported"
    summary = {"registeredAt": REGISTERED_AT, "first": days[0].isoformat(), "last": days[-1].isoformat(), "t86Days": len(t86_days),
               "missingT86": [d.isoformat() for d, h_ in zip(days, has) if not h_][:50], "stocks": N,
               "results": res, "decision": dec}
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"decision": dec, "first": summary["first"], "last": summary["last"], "t86Days": len(t86_days), "h5": res["h5"]}, ensure_ascii=False))


if __name__ == "__main__":
    main(*sys.argv[1:5])
