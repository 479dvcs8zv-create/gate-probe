#!/usr/bin/env python3
"""第 59 輪：全球資金「注意清單」——勾的項目越多，是不是越要注意（之後再跌一成的機率越高）。
擁有者 2026-12-02 07:52「透過哪些指標來反應現在整體全球經濟資金結構在那個階段 我記得勾起選項越多越要注意」；
參考「大叔美股筆記」檢查清單與阮慕驊（TVBS 2026-10-30）提到的台股資金訊號。門檻事先寫定（REGISTERED_AT）。
這輪問的是「注意程度」（之後波動與再跌的機率），不是買賣訊號。

用法：python3 -I tools/round59_caution_checklist_backtest.py <url-probe 資料夾,...（美股＋FRED＋新台幣＋法人）> <taiex_usd.csv> <報酬指數資料夾,...> <股價資料夾> <營收 revenue.csv.gz> <輸出資料夾>

一、清單（每一項「成立」＝要注意；美股收盤隔天才用、FRED 晚兩天才用、月營收 M＋1 月 11 日起才用；台股當天收盤後算，隔天起看結果）
全球資金與經濟
 G1 美國 10 年期殖利率（DGS10）20 筆上升 ≥ 0.25 個百分點。
 G2 Baa 信用利差（BAA10Y）20 筆擴大 > 0.20 個百分點。
 G3 美元走強：廣義美元指數（DTWEXBGS）20 筆上漲 > 2%。
 G4 VIX > 25。
美股
 U1 標普 500 收盤 < 200 日線。
 U2 那斯達克綜合指數收盤 < 50 日線。
台股
 T1 加權指數收盤 < 60 日線。
 T2 站上 60 日線的股票 < 40%（同第 57 輪）。
 T3 全市場月營收年增 < 0（同一批公司今年 ÷ 去年 − 1）。
台股資金（阮慕驊提到的）
 F1 新台幣 20 筆貶值 > 2%（DEXTAUS 上升 > 2%）。
 F2 外資（外資＋外資自營）現貨 20 日累計買賣超，低於前 750 個交易日同一數值的第 20 百分位（大賣；用自己的歷史比，避免市場變大後門檻失真）。
 F3 外資台指期（TX）未平倉淨空單 > 9 萬口（阮慕驊的門檻）。FinMind 只有 2018-06 以後的資料 → 不算進勾選數，只單獨列數字。
- 勾選數＝G1～F2 共 11 項裡成立的項數；任一項缺值的那天不算（不補）。

二、結果（分 2006–2015、2016–最後；最後＝所有資料都有的最後一天）
- 分四組：0–2 項、3–4 項、5–6 項、7 項以上。
- 每組：天數、之後 60 個交易日內加權報酬指數再跌 10% 以上的機率、之後 60 日平均報酬、之後 60 日實際波動（日報酬標準差年化）。
- 每一項單獨：成立 vs 不成立時，之後 60 日再跌 10% 的機率（只列數字）。

三、事先寫定的判斷
- 兩段都滿足「再跌 10% 的機率隨組別不下降（0–2 ≤ 3–4 ≤ 5–6 ≤ 7+；某組少於 40 天就跳過那組）」而且「最高組 ≥ 最低組的 2 倍」→ 支持「勾越多越要注意」。
  網站就顯示：勾了哪幾項、共幾項，和「歷史上同一組，之後 60 天再跌一成的機率」。
- 否則不支持：網站只列各項數字，不給勾選數的意思。
- 結果只寫進 gate-probe；網站要擁有者看過、同意後才改。
"""
import csv
import datetime as dt
import gzip
import json
import os
import math
import statistics
import sys
from bisect import bisect_right
from collections import defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from round53_macro_tail_backtest import load_return_index  # noqa: E402
from round57_market_risk_state_backtest import breadth_series, revenue_yoy  # noqa: E402
from round58_us_conditions_sectors_backtest import Avail, load_probe  # noqa: E402

REGISTERED_AT = "2026-12-02 07:55 台北"
D = dt.date
SPLIT = D(2016, 1, 1)
ITEMS = ["G1", "G2", "G3", "G4", "U1", "U2", "T1", "T2", "T3", "F1", "F2"]
BUCKETS = (("0-2", 0, 2), ("3-4", 3, 4), ("5-6", 5, 6), ("7+", 7, 99))


def load_extra(folders):
    fred, foreign, fut = defaultdict(list), defaultdict(float), {}
    for folder in folders.split(","):
        p = Path(folder)
        for line in (p / "index.jsonl").read_text().splitlines():
            m = json.loads(line); b = p / f"{m['n']}.body"
            if m.get("http_status") != "200" or not b.exists():
                continue
            url = m["url"]
            if "fredgraph.csv" in url:
                sid = url.split("id=")[1].split("&")[0]
                for r in csv.DictReader(b.read_text().splitlines()):
                    try:
                        fred[sid].append((D.fromisoformat(r.get("observation_date") or r["DATE"]), float(r[sid])))
                    except (KeyError, TypeError, ValueError):
                        pass
            elif "TaiwanStockTotalInstitutionalInvestors" in url:
                for r in json.loads(b.read_text()).get("data") or []:
                    if r.get("name") in ("Foreign_Investor", "Foreign_Dealer_Self"):
                        foreign[D.fromisoformat(r["date"])] += float(r["buy"]) - float(r["sell"])
            elif "TaiwanFuturesInstitutionalInvestors" in url:
                for r in json.loads(b.read_text()).get("data") or []:
                    if r.get("institutional_investors") == "外資":
                        fut[D.fromisoformat(r["date"])] = r["long_open_interest_balance_volume"] - r["short_open_interest_balance_volume"]
    return {k: sorted(set(v)) for k, v in fred.items()}, dict(sorted(foreign.items())), fut


def main(probes, taiex_csv, tri_folders, price_folder, revenue_path, out):
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    yahoo, fred58, _ = load_probe(probes)
    fred, foreign, fut = load_extra(probes)
    for k, v in fred58.items():
        fred.setdefault(k, v)
    usd, vixr = [], []
    with open(taiex_csv, newline="") as f:
        for r in csv.DictReader(f):
            d = D.fromisoformat(r["date"])
            if r.get("dtwexbgs"):
                usd.append((d, float(r["dtwexbgs"])))
            if r.get("vixcls"):
                vixr.append((d, float(r["vixcls"])))
            if r.get("taiex_close"):
                pass
    price = {}
    with open(taiex_csv, newline="") as f:
        for r in csv.DictReader(f):
            if r.get("taiex_close"):
                price[D.fromisoformat(r["date"])] = float(r["taiex_close"])
    tri = load_return_index(tri_folders)
    breadth = breadth_series(price_folder)
    rev = revenue_yoy(revenue_path); rdates = [a for a, _, _ in rev]
    s10, baa, dollar, twd = Avail(fred["DGS10"], 2), Avail(fred["BAA10Y"], 2), Avail(usd, 2), Avail(fred["DEXTAUS"], 2)
    vx, spx, ndq = Avail(vixr, 1), Avail(yahoo["^GSPC"], 1), Avail(yahoo["^IXIC"], 1)
    pdays = sorted(price); pv = [price[d] for d in pdays]; pidx = {d: i for i, d in enumerate(pdays)}
    fdays = sorted(foreign); fval = [foreign[d] for d in fdays]
    f20 = {fdays[i]: sum(fval[i - 19:i + 1]) for i in range(19, len(fdays))}; f20d = sorted(f20); f20v = [f20[d] for d in f20d]
    end = min(max(tri), max(breadth), max(fdays))
    days = [d for d in sorted(tri) if D(2006, 1, 1) <= d <= end and d in pidx]; n = len(days); tv = [tri[d] for d in days]

    def chg(a, t, h=20, pct=False):
        k = a.upto(t)
        if k <= h:
            return None
        return a.v[k - 1] / a.v[k - 1 - h] - 1 if pct else a.v[k - 1] - a.v[k - 1 - h]

    def below_ma(a, t, w):
        k = a.upto(t)
        return None if k < w else a.v[k - 1] < sum(a.v[k - w:k]) / w

    items, futnet = [], []
    for t in days:
        i = pidx[t]; k = vx.upto(t); j = bisect_right(rdates, t) - 1
        g1, g2, g3, g4 = chg(s10, t), chg(baa, t), chg(dollar, t, pct=True), (vx.v[k - 1] if k and (t - vx.d[k - 1]).days <= 7 else None)
        f1 = chg(twd, t, pct=True)
        fi = bisect_right(f20d, t) - 1
        f2 = None
        if fi >= 750 and f20d[fi] == t:
            hist = f20v[fi - 750:fi]; f2 = f20v[fi] < float(np.percentile(hist, 20))
        b = breadth.get(t)
        row = {"G1": None if g1 is None else g1 >= 0.25, "G2": None if g2 is None else g2 > 0.20, "G3": None if g3 is None else g3 > 0.02,
               "G4": None if g4 is None else g4 > 25, "U1": below_ma(spx, t, 200), "U2": below_ma(ndq, t, 50),
               "T1": None if i < 59 else pv[i] < sum(pv[i - 59:i + 1]) / 60, "T2": None if b is None else b < 0.40,
               "T3": None if j < 0 or (t - rev[j][0]).days > 70 else rev[j][2] < 0, "F1": None if f1 is None else f1 > 0.02, "F2": f2}
        # 07:56 修正（只改報表）：numpy 布林值用 `is True` 判斷會失準，單項統計把 T2 算成 0 天；勾選數本來就用 bool()，不受影響。
        items.append({k: None if v is None else bool(v) for k, v in row.items()})
        fd = [d for d in fut if d <= t]
        futnet.append(fut[max(fd)] if fd and (t - max(fd)).days <= 7 else None) if fut else futnet.append(None)
    cnt = [None if any(r[k] is None for k in ITEMS) else sum(bool(r[k]) for k in ITEMS) for r in items]
    dd10 = [min(tv[i + 1:i + 61]) / tv[i] - 1 <= -0.10 if i + 60 < n else None for i in range(n)]
    fwd = [tv[i + 60] / tv[i] - 1 if i + 60 < n else None for i in range(n)]
    vol = [float(np.std([tv[k] / tv[k - 1] - 1 for k in range(i + 1, i + 61)]) * math.sqrt(250)) if i + 60 < n else None for i in range(n)]
    mean = lambda xs: statistics.fmean(xs) if xs else None  # noqa: E731
    summary = {"registeredAt": REGISTERED_AT, "first": days[0].isoformat(), "last": days[-1].isoformat(), "buckets": {}, "items": {}, "f3": {}, "checks": {}}
    passes = []
    for pname, lo, hi in (("2006-2015", D(1900, 1, 1), SPLIT), ("2016-", SPLIT, D(2100, 1, 1))):
        rows = {}
        for name, a, b in BUCKETS:
            ids = [i for i in range(n) if lo <= days[i] < hi and cnt[i] is not None and a <= cnt[i] <= b and dd10[i] is not None]
            rows[name] = {"days": len(ids), "p_dd10": mean([dd10[i] for i in ids]), "fwd60": mean([fwd[i] for i in ids]), "vol60": mean([vol[i] for i in ids])}
        summary["buckets"][pname] = rows
        seq = [rows[nm]["p_dd10"] for nm, _, _ in BUCKETS if rows[nm]["days"] >= 40]
        ok = len(seq) >= 2 and all(seq[k] <= seq[k + 1] for k in range(len(seq) - 1)) and seq[-1] >= 2 * seq[0]
        summary["checks"][pname] = {"p_dd10_seq": seq, "pass": ok}; passes.append(ok)
        summary["items"][pname] = {k: {"on_days": len(on := [i for i in range(n) if lo <= days[i] < hi and items[i][k] is True and dd10[i] is not None]),
                                       "p_on": mean([dd10[i] for i in on]),
                                       "p_off": mean([dd10[i] for i in range(n) if lo <= days[i] < hi and items[i][k] is False and dd10[i] is not None])} for k in ITEMS}
    on = [i for i in range(n) if futnet[i] is not None and futnet[i] < -90000 and dd10[i] is not None]
    off = [i for i in range(n) if futnet[i] is not None and futnet[i] >= -90000 and dd10[i] is not None]
    summary["f3"] = {"from": next((days[i].isoformat() for i in range(n) if futnet[i] is not None), None), "on_days": len(on), "p_on": mean([dd10[i] for i in on]), "p_off": mean([dd10[i] for i in off]),
                     "min_net": min((x for x in futnet if x is not None), default=None)}
    summary["decision"] = "supported" if all(passes) else "not_supported"
    if os.environ.get("REVIEW_EPISODES") == "1":
        # 2026-12-05 外部審查（Gemini）後加的報表，預設不啟用：每組的天數集中在幾段（相隔超過 20 個交易日算新的一段）。
        ep = {}
        for pname, lo, hi in (("2006-2015", D(1900, 1, 1), SPLIT), ("2016-", SPLIT, D(2100, 1, 1))):
            for name, a, b in BUCKETS:
                ids = [i for i in range(n) if lo <= days[i] < hi and cnt[i] is not None and a <= cnt[i] <= b and dd10[i] is not None]
                k = sum(1 for p0, p1 in zip([None] + ids, ids) if p0 is None or p1 - p0 > 20)
                ep.setdefault(pname, {})[name] = {"days": len(ids), "episodes": k}
        summary["episodes"] = ep
    last = max(i for i in range(n) if cnt[i] is not None)
    summary["latest"] = {"date": days[last].isoformat(), "count": cnt[last], "items": {k: bool(items[last][k]) for k in ITEMS}, "fut_net": futnet[last]}
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o)), encoding="utf-8")
    print(json.dumps({"decision": summary["decision"], "checks": summary["checks"], "latest": summary["latest"]}, ensure_ascii=False, default=lambda o: o.item() if hasattr(o, "item") else str(o)))


if __name__ == "__main__":
    main(*sys.argv[1:7])
