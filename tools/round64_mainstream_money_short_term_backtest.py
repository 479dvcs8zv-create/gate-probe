#!/usr/bin/env python3
"""第 64 輪：「主流資金」流進去的族群，短線（之後 5、10 個交易日）會不會比較強？
擁有者 2026-12-02 20:08「重點我想要有辦法判斷 主流資金流向哪裡 這樣是否對短線有利？」。規則在看結果前寫定（REGISTERED_AT）。

用法：python3 -I tools/round64_mainstream_money_short_term_backtest.py <股價資料夾> <TaiwanStockInfo 所在的 url-probe 資料夾> <輸出資料夾>

一、資料
- 上市＋上櫃普通股（4 碼、第一碼 1～9）每天的還原報酬和成交金額（gate-probe 回測股價檔，2007-07～2026-10-22；上櫃 2007-07 起）。
- 族群＝FinMind 產業分類（電子工業有細分的用細分；同義名稱合併）。當天至少 8 檔有資料的族群才算。用的是目前的分類，舊資料可能改過，須註明。
- 族群報酬＝成分股等權平均；大盤＝所有股票等權平均。

二、「主流資金流向」怎麼量（事先寫定；收盤後就算得出來）
- 成交比重：族群成交金額 ÷ 全市場成交金額。
- S1 資金湧入＝最近 5 天的成交比重 ÷ 再往前 60 天（t−64～t−5）的成交比重 − 1。取最高的 3 個族群。
- S3 量價齊揚＝最近 5 天比大盤強（族群 5 日報酬 > 大盤）的族群裡，S1 最高的 3 個。
- 只列數字：S2 最近 5 天最強的 3 個族群（只看價格）。

三、短線結果
- 訊號日 t 收盤算好，隔天 t+1 收盤進場（保守，不用 t 的收盤價），之後 h＝5、10 個交易日的族群報酬 − 大盤報酬。
- 每 h 天檢查一次（不重疊）。分 2007-07～2015、2016～2026-10。

四、事先寫定的判斷（S1、S3 各自判斷）
- 主要看 h＝5：兩段都「前 3 名族群平均比大盤強（> 0）而且贏大盤的次數 ≥ 55%」→ 支持；只有一段 → 部分支持；都沒有 → 不支持。
- h＝10、前 3 名 − 後 3 名、S2 只列數字。

五、網站怎麼用（事先寫定）
- S1 或 S3 支持 → v269 資金流向區加「資金湧入族群」前 3 名，附歷史上之後 5 天比大盤強多少、贏的比例。
- 部分支持 → 只列前 3 名和數字，註明不穩定；不支持 → 只列成交比重最高、增加最多的族群（描述現在），註明「跟進短線沒有優勢」。
- 結果只寫進 gate-probe；網站要擁有者看過、同意後才改。
"""
import datetime as dt
import json
import os
import statistics
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from stock_signal_backtest import load  # noqa: E402

REGISTERED_AT = "2026-12-02 20:09 台北"
D = dt.date
SYN = {"金融業": "金融保險", "其他電子類": "其他電子業", "電子通路類": "電子通路業", "數位雲端類": "數位雲端", "綠能環保類": "綠能環保", "居家生活類": "居家生活",
       "運動休閒類": "運動休閒", "農業科技業": "農業科技", "觀光事業": "觀光餐旅", "化學生技醫療": "生技醫療業"}
SKIP = {"ETF", "上櫃指數股票型基金(ETF)", "上櫃ETF", "其他", "所有證券", "Index", "大盤", "ETN", "指數投資證券(ETN)", "存託憑證", "受益證券", "創新板股票", "創新版股票"}
PERIODS = (("2007-2015", D(2007, 7, 1), D(2016, 1, 1)), ("2016-", D(2016, 1, 1), D(2100, 1, 1)))


def industries(folder):
    p = Path(folder); cats = defaultdict(list)
    for line in (p / "index.jsonl").read_text().splitlines():
        m = json.loads(line)
        if "TaiwanStockInfo" in m["url"]:
            for r in json.loads((p / f"{m['n']}.body").read_bytes())["data"]:
                if r["type"] in ("twse", "tpex"):
                    cats[r["stock_id"]].append(r["industry_category"])
    out = {}
    for code, cs in cats.items():
        cs = [SYN.get(c, c) for c in cs if c not in SKIP]
        spec = [c for c in cs if c != "電子工業"]
        if cs:
            out[code] = spec[0] if spec else cs[0]
    return out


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
    cnt = valid.astype(float) @ member                       # T × G：有報酬的檔數
    gret = np.where(cnt >= 8, (R0 @ member) / np.maximum(cnt, 1), np.nan)
    mret = np.nanmean(R, axis=1)
    gval = V @ member; tval = V.sum(axis=1)

    def cum(x, a, b):  # 第 a+1～b 天的累積報酬
        seg = x[a + 1:b + 1]
        return np.prod(1 + seg, axis=0) - 1

    def signals(t):
        if t < 65:
            return None
        s5 = gval[t - 4:t + 1].sum(0) / tval[t - 4:t + 1].sum()
        s60 = gval[t - 64:t - 4].sum(0) / tval[t - 64:t - 4].sum()
        ok = (cnt[t - 4:t + 1].min(0) >= 8) & (s60 > 0) & ~np.isnan(cum(gret, t - 5, t))
        s1 = np.where(ok, s5 / np.where(s60 > 0, s60, 1) - 1, np.nan)
        rel5 = cum(gret, t - 5, t) - cum(mret, t - 5, t)
        return s1, rel5, ok

    res = {}
    for h in (5, 10):
        rows = []
        for t in range(65, T - h - 1, h):
            sg = signals(t)
            if sg is None:
                continue
            s1, rel5, ok = sg
            if ok.sum() < 15:
                continue
            fwd = cum(gret, t + 1, t + 1 + h) - cum(mret, t + 1, t + 1 + h)
            # 2026-12-12 起預設（2026-12-05 外部審查後先做成選項）：先用訊號當時就知道的資料排名，之後報酬缺值的才在算平均時拿掉（原本排名前就先拿掉）。
            # ORIGINAL_TIMING=1 只用來重現 2026-12-02 原始結果；STRICT_TIMING=1 仍可用，等同預設。
            okf = ok & ~np.isnan(fwd) if os.environ.get("ORIGINAL_TIMING") == "1" else ok
            idx = np.where(okf)[0]
            if len(idx) < 15:
                continue
            o1 = idx[np.argsort(-s1[idx])]; top1, bot1 = o1[:3], o1[-3:]
            pos = idx[rel5[idx] > 0]; o3 = pos[np.argsort(-s1[pos])]; top3 = o3[:3]
            o2 = idx[np.argsort(-rel5[idx])]; top2, bot2 = o2[:3], o2[-3:]
            rows.append({"t": days[t], "S1": nmean(fwd[top1]), "S1spread": diff(nmean(fwd[top1]), nmean(fwd[bot1])),
                         "S3": nmean(fwd[top3]) if len(top3) == 3 else None, "S2": nmean(fwd[top2]), "S2spread": diff(nmean(fwd[top2]), nmean(fwd[bot2]))})
        for pname, lo, hi in PERIODS:
            sel = [r for r in rows if lo <= r["t"] < hi]; st = {"n": len(sel)}
            for k in ("S1", "S1spread", "S3", "S2", "S2spread"):
                v = [r[k] for r in sel if r[k] is not None]
                st[k] = {"mean": statistics.fmean(v) if v else None, "hit": sum(1 for x in v if x > 0) / len(v) if v else None, "n": len(v)}
            res.setdefault(f"h{h}", {})[pname] = st
    dec = {}
    for k in ("S1", "S3"):
        ok = [res["h5"][p][k]["mean"] is not None and res["h5"][p][k]["mean"] > 0 and res["h5"][p][k]["hit"] >= 0.55 for p, _, _ in PERIODS]
        dec[k] = "supported" if all(ok) else "partial" if any(ok) else "not_supported"
    t = T - 1; s1, rel5, ok = signals(t)
    s5 = gval[t - 4:t + 1].sum(0) / tval[t - 4:t + 1].sum()
    latest = sorted([{"group": groups[k], "share5": float(s5[k]), "inflow": float(s1[k]), "rel5": float(rel5[k])} for k in range(len(groups)) if ok[k]], key=lambda x: -x["inflow"])
    summary = {"registeredAt": REGISTERED_AT, "first": days[0].isoformat(), "last": days[-1].isoformat(), "stocks": N, "groups": len(groups),
               "results": res, "decision": dec, "latest": {"date": days[-1].isoformat(), "byInflow": latest}}
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"decision": dec, "results": res}, ensure_ascii=False))


if __name__ == "__main__":
    main(*sys.argv[1:4])
