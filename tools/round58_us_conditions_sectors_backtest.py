#!/usr/bin/env python3
"""第 58 輪：照文章的美股條件、加上美股 11 大板塊輪動，看台股之後的結果。
擁有者 2026-12-02 02:24「做吧 而且我抓美股11大板塊的資金流向…台股跟美股納斯達克連動比例高…對比台股資金輪動」。
參考「大叔美股筆記」轉折檢查清單；文章的門檻照抄，沒寫數字的由這裡事先寫定。規則在看結果前寫定（REGISTERED_AT）。

用法：python3 -I tools/round58_us_conditions_sectors_backtest.py <url-probe 資料夾（美股＋FRED＋台股產業）> <taiex_usd.csv> <報酬指數資料夾,...> <股價資料夾> <輸出資料夾>

一、資料與不偷看
- 美股：Yahoo chart API 的 ^GSPC、^IXIC、^SOX 收盤；SPY 與 11 個板塊 ETF（XLK、XLC、XLY、XLP、XLF、XLI、XLV、XLE、XLB、XLU、XLRE）還原收盤。
- FRED：BAA10Y（Moody's Baa 公司債 − 10 年期公債，代替文章的高收益債利差；後者只有 2023-11 以後）、DGS10。VIX 用 taiex_usd.csv 的 FRED VIXCLS。
- 台股：加權報酬指數（含股利，MFI94U）算報酬與跌幅；個股股價（還原）；產業分類用 FinMind TaiwanStockInfo（目前的分類，舊資料可能改過分類，須註明）。
- 時間：美股日期 d 的收盤，台股 d＋1 天（含）以後才用；FRED（BAA10Y、DGS10）d＋2 天以後才用。台股每天收盤後算狀態，持有從下一個交易日起。
- 期間：2006–2015、2016–最後（最後＝所有資料都有的最後一天）。

二、A「文章的轉折訊號」（四個都成立）
1. 標普 500 收盤 ≥ 50 日線而且 ≥ 200 日線（文章：指數站回 50／200 日線）。
2. VIX ≤ 25，而且前 60 個美股交易日內曾經 ≥ 35（文章：VIX 自高點 35 回到 20–25）。只列數字：曾經 ≥ 30。
3. 信用利差回穩：BAA10Y 20 筆變化 ≤ 0。
4. 10 年期公債殖利率不再快速上升：DGS10 20 筆變化 < +0.25 個百分點。
- 事件＝四個都成立的第一天（前一天不是四個都成立）；之後 120 個交易日內不重複算。
- 看事件後台股報酬指數 60／120／250 個交易日報酬，和同期間所有交易日平均比。
- 判斷（事先寫定）：每段至少 3 次事件，否則該段樣本不足；判斷得了的每段都「事件後 120 日平均 > 所有交易日 120 日平均」→ 支持。

三、B「美股風險狀態」（同第 57 輪的做法，改用美股）
- 條件：① 指數收盤 < 50 日線；② < 200 日線；③ VIX > 25；④ BAA10Y 20 筆變化 > +0.20 個百分點。
- 兩個版本都判斷：B-SPX（指數用標普 500）、B-NDQ（指數用那斯達克綜合指數；擁有者：台股跟那斯達克連動高）。
- 判斷（同第 57 輪）：兩段都「風險數 ≥ 3 組之後 60 日平均報酬比 ≤ 1 組低 2 個百分點以上，而且 60 日內再跌 10% 的機率較高」→ 有區分力。
  另列：≥ 3 組與 ≤ 1 組「再跌 10% 機率」的差，和第 57 輪（台股自己的條件）並列比較。

四、C「美股 11 大板塊輪動」
- C1 攻守：攻擊型＝XLK、XLY、XLC、XLI、XLF、XLE、XLB；防守型＝XLP、XLU、XLV、XLRE（同網站「美股攻守零軸」）。
  每天：各 ETF 20 日報酬 − SPY 20 日報酬；攻擊型平均 − 防守型平均（攻擊型至少 5 檔、防守型至少 3 檔有資料）。> 0＝資金偏攻擊。
  判斷：兩段都「> 0 時台股之後 60 日平均報酬比 ≤ 0 時高 1 個百分點以上」→ 支持當方向參考。
- C2 美股科技領漲 → 台股電子：XLK 20 日報酬 − SPY 20 日報酬 > 0＝科技領漲。
  台股電子股＝產業分類含「電子」或為半導體業、電腦及週邊設備業、光電業、通信網路業、資訊服務業；其餘為非電子。
  每 5 個交易日：合格股票（收盤 ≥ 10、前 20 日均額 ≥ 1,000 萬）之後 60 日報酬，電子平均 − 非電子平均。
  判斷：兩段都「科技領漲時，電子減非電子的 60 日差，比不領漲時高 1 個百分點以上」→ 支持。

五、只列數字（不判斷）：「美股感冒、台股地震」
- 標普 500 每次從高點跌 ≥ 10% 的期間，加權報酬指數同期最大跌幅；台股 t 日報酬和美股 t−1 日報酬的相關係數（標普、那斯達克、費半）。
- 結果只寫進 gate-probe；網站要擁有者看過、同意後才改。
"""
import csv
import datetime as dt
import json
import statistics
import sys
from bisect import bisect_right
from collections import defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from round53_macro_tail_backtest import load_return_index  # noqa: E402
from stock_signal_backtest import load  # noqa: E402

REGISTERED_AT = "2026-12-02 02:27 台北"
D = dt.date
SPLIT = D(2016, 1, 1)
ATTACK = ["XLK", "XLY", "XLC", "XLI", "XLF", "XLE", "XLB"]
DEFENSE = ["XLP", "XLU", "XLV", "XLRE"]
ELEC = {"半導體業", "電腦及週邊設備業", "光電業", "通信網路業", "資訊服務業"}


def load_probe(folders):
    # 2026-12-02 02:28 修正（只改讀檔，規則不變）：FRED 第一次抓取逾時，改分段另抓一次放在第二個資料夾；資料夾用逗號分隔、FRED 分段合併。
    yahoo, fred, info = {}, {}, None
    for folder in folders.split(","):
      p = Path(folder)
      for line in (p / "index.jsonl").read_text().splitlines():
        meta = json.loads(line)
        if not (p / f"{meta['n']}.body").exists() or meta.get("http_status") != "200":
            continue
        body = (p / f"{meta['n']}.body").read_bytes(); url = meta["url"]
        if "finance.yahoo.com" in url:
            sym = url.split("/chart/")[1].split("?")[0].replace("%5E", "^")
            res = json.loads(body)["chart"]["result"][0]
            ts = res["timestamp"]; q = res["indicators"]["quote"][0]["close"]
            adj = (res["indicators"].get("adjclose") or [{}])[0].get("adjclose") or q
            vals = adj if not sym.startswith("^") else q
            yahoo[sym] = sorted({dt.datetime.utcfromtimestamp(t).date(): v for t, v in zip(ts, vals) if v is not None and v > 0}.items())
        elif "fred.stlouisfed.org" in url:
            sid = url.split("id=")[1].split("&")[0]; rows = []
            for r in csv.DictReader(body.decode().splitlines()):
                d = r.get("observation_date") or r.get("DATE"); v = r.get(sid)
                try:
                    rows.append((D.fromisoformat(d), float(v)))
                except (TypeError, ValueError):
                    pass
            fred[sid] = sorted(set(fred.get(sid, []) + rows))
        elif "TaiwanStockInfo" in url:
            info = {}
            for r in json.loads(body)["data"]:
                info.setdefault(r["stock_id"], r["industry_category"])
    return yahoo, fred, info


class Avail:
    """觀測序列；日期 d 的值從 d＋lag 天起可用。upto(t)＝台股日 t 可用的筆數。"""
    def __init__(self, rows, lag):
        self.d = [x[0] for x in rows]; self.v = [x[1] for x in rows]; self.a = [x[0] + dt.timedelta(days=lag) for x in rows]
    def upto(self, t):
        return bisect_right(self.a, t)


def ma(v, k, n):
    return sum(v[n - k:n]) / k if n >= k else None


def main(probe, taiex_csv, tri_folders, price_folder, out):
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    yahoo, fred, info = load_probe(probe)
    vix = []
    with open(taiex_csv, newline="") as f:
        for r in csv.DictReader(f):
            if r.get("vixcls"):
                vix.append((D.fromisoformat(r["date"]), float(r["vixcls"])))
    tri = load_return_index(tri_folders)
    spx, ndq, sox = (Avail(yahoo[s], 1) for s in ("^GSPC", "^IXIC", "^SOX"))
    vx = Avail(vix, 1); baa = Avail(fred["BAA10Y"], 2); t10 = Avail(fred["DGS10"], 2)
    etf = {s: Avail(yahoo[s], 1) for s in ["SPY"] + ATTACK + DEFENSE if s in yahoo}
    end = min(max(tri), yahoo["^GSPC"][-1][0] + dt.timedelta(days=1), vix[-1][0] + dt.timedelta(days=1), fred["BAA10Y"][-1][0] + dt.timedelta(days=2))
    days = [d for d in sorted(tri) if D(2006, 1, 1) <= d <= end]; n = len(days); tv = [tri[d] for d in days]
    fwd = {h: [tv[i + h] / tv[i] - 1 if i + h < n else None for i in range(n)] for h in (20, 60, 120, 250)}
    dd10 = [min(tv[i + 1:i + 61]) / tv[i] - 1 <= -0.10 if i + 60 < n else None for i in range(n)]

    def idx_state(s, t):
        k = s.upto(t); v = s.v[:k]
        if k < 200:
            return None
        return v[-1], ma(v, 50, k), ma(v, 200, k)

    def chg(s, t, h=20):
        k = s.upto(t)
        return s.v[k - 1] - s.v[k - 1 - h] if k > h else None

    def ret20(s, t):
        k = s.upto(t)
        return s.v[k - 1] / s.v[k - 21] - 1 if k > 20 else None

    A, A30, Bs, Bn, C1, C2x = [], [], [], [], [], []
    for t in days:
        sp = idx_state(spx, t); nq = idx_state(ndq, t); k = vx.upto(t); vv = vx.v[:k]
        vnow = vv[-1] if k else None; vmax60 = max(vv[-61:-1]) if k > 61 else None
        b20, d20 = chg(baa, t), chg(t10, t)
        okA = None if None in (sp, vnow, vmax60, b20, d20) else (sp[0] >= sp[1] and sp[0] >= sp[2], vnow <= 25 and vmax60 >= 35, b20 <= 0, d20 < 0.25)
        A.append(None if okA is None else all(okA))
        A30.append(None if okA is None else (okA[0] and vnow <= 25 and vmax60 >= 30 and okA[2] and okA[3]))
        for out_list, st in ((Bs, sp), (Bn, nq)):
            out_list.append(None if None in (st, vnow, b20) else int(st[0] < st[1]) + int(st[0] < st[2]) + int(vnow > 25) + int(b20 > 0.20))
        spy = ret20(etf["SPY"], t)
        att = [r - spy for s in ATTACK if s in etf and (r := ret20(etf[s], t)) is not None] if spy is not None else []
        dfn = [r - spy for s in DEFENSE if s in etf and (r := ret20(etf[s], t)) is not None] if spy is not None else []
        C1.append(statistics.fmean(att) - statistics.fmean(dfn) if len(att) >= 5 and len(dfn) >= 3 else None)
        xk = ret20(etf["XLK"], t)
        C2x.append(xk - spy if xk is not None and spy is not None else None)

    periods = (("2006-2015", D(1900, 1, 1), SPLIT), ("2016-", SPLIT, D(2100, 1, 1)))
    inp = lambda i, lo, hi: lo <= days[i] < hi  # noqa: E731
    mean = lambda xs: statistics.fmean(xs) if xs else None  # noqa: E731
    summary = {"registeredAt": REGISTERED_AT, "first": days[0].isoformat(), "last": days[-1].isoformat(), "A": {}, "B": {}, "C1": {}, "C2": {}, "facts": {}, "checks": {}}

    # A：事件
    for name, sig in (("A", A), ("A30", A30)):
        ev, last = [], -10**9
        for i in range(1, n):
            if sig[i] and not sig[i - 1] and i - last >= 120:
                ev.append(i); last = i
        res = {"events": [{"date": days[i].isoformat(), **{f"r{h}": fwd[h][i] for h in (60, 120, 250)}} for i in ev]}
        for pname, lo, hi in periods:
            e = [i for i in ev if inp(i, lo, hi)]
            res[pname] = {"events": len(e), **{f"event_{h}": mean([fwd[h][i] for i in e if fwd[h][i] is not None]) for h in (60, 120, 250)},
                          **{f"all_{h}": mean([fwd[h][i] for i in range(n) if inp(i, lo, hi) and fwd[h][i] is not None]) for h in (60, 120, 250)},
                          "event_count_120": sum(fwd[120][i] is not None for i in e)}
        summary["A"][name] = res
    chk = {}
    for pname, _, _ in periods:
        r = summary["A"]["A"][pname]
        chk[pname] = {"result": "insufficient", "events": r["event_count_120"]} if r["event_count_120"] < 3 else {"result": "better" if r["event_120"] > r["all_120"] else "not_better", "event_120": r["event_120"], "all_120": r["all_120"]}
    judged = [c for c in chk.values() if c["result"] != "insufficient"]
    summary["checks"]["A"] = chk
    decision = {"A": "insufficient_sample" if not judged else "supported" if all(c["result"] == "better" for c in judged) else "not_supported"}

    # B：美股風險狀態
    for name, sig in (("B-SPX", Bs), ("B-NDQ", Bn)):
        res, passes = {}, []
        for pname, lo, hi in periods:
            g = defaultdict(list)
            for i in range(n):
                if inp(i, lo, hi) and sig[i] is not None and fwd[60][i] is not None:
                    g[sig[i]].append(i)
            row = {}
            for key, sel in [(str(c), [c]) for c in range(5)] + [("le1", [0, 1]), ("ge3", [3, 4])]:
                ids = [i for c in sel for i in g.get(c, [])]
                row[key] = {"days": len(ids), "fwd60": mean([fwd[60][i] for i in ids]), "p_dd10": mean([dd10[i] for i in ids])}
            res[pname] = row
            ge, le = row["ge3"], row["le1"]
            ok = None if ge["days"] < 60 else (ge["fwd60"] <= le["fwd60"] - 0.02 and ge["p_dd10"] > le["p_dd10"])
            passes.append(ok)
            res[pname]["check"] = {"fwd_gap": None if ge["fwd60"] is None else ge["fwd60"] - le["fwd60"], "dd_gap": None if ge["p_dd10"] is None else ge["p_dd10"] - le["p_dd10"], "pass": ok}
        summary["B"][name] = res
        decision[name] = "insufficient_sample" if None in passes else "discriminates" if all(passes) else "does_not_discriminate"

    # C1：攻守
    c1p = []
    for pname, lo, hi in periods:
        on = [i for i in range(n) if inp(i, lo, hi) and C1[i] is not None and C1[i] > 0]
        off = [i for i in range(n) if inp(i, lo, hi) and C1[i] is not None and C1[i] <= 0]
        r = {h: {"on": mean([fwd[h][i] for i in on if fwd[h][i] is not None]), "off": mean([fwd[h][i] for i in off if fwd[h][i] is not None])} for h in (20, 60)}
        ok = r[60]["on"] is not None and r[60]["off"] is not None and r[60]["on"] >= r[60]["off"] + 0.01
        summary["C1"][pname] = {"days_on": len(on), "days_off": len(off), "fwd": r, "pass": ok}; c1p.append(ok)
    decision["C1"] = "supported" if all(c1p) else "not_supported"
    summary["C1"]["latest"] = {"date": days[max(i for i in range(n) if C1[i] is not None)].isoformat(), "value": C1[max(i for i in range(n) if C1[i] is not None)]}

    # C2：美股科技領漲 → 台股電子相對非電子
    series, _ = load(price_folder)
    is_elec = lambda c: (info or {}).get(c) is not None and ("電子" in info[c] or info[c] in ELEC)  # noqa: E731
    cal = sorted({d for rows in series.values() for d, *_ in rows}); evald = set(cal[::5]); per_day = defaultdict(lambda: [[], []])
    for (market, code), rows in series.items():
        if len(rows) < 80 or code not in (info or {}):
            continue
        ret = np.array([0.0 if r[2] is None else r[2] for r in rows]); ret[0] = 0.0; adj = np.cumprod(1 + ret)
        val = np.array([r[3] for r in rows]); cv = np.concatenate([[0.0], np.cumsum(val)])
        for i in range(20, len(rows) - 60):
            d = rows[i][0]
            if d not in evald or rows[i][1] < 10 or (cv[i + 1] - cv[i - 19]) / 20 < 1e7:
                continue
            per_day[d][0 if is_elec(code) else 1].append(adj[i + 60] / adj[i] - 1)
    dpos = {d: i for i, d in enumerate(days)}; spread = {}
    for d, (e, o) in per_day.items():
        if len(e) >= 30 and len(o) >= 30 and d in dpos and C2x[dpos[d]] is not None:
            spread[d] = (statistics.fmean(e) - statistics.fmean(o), C2x[dpos[d]] > 0)
    c2p = []
    for pname, lo, hi in periods:
        lead = [v for d, (v, f) in spread.items() if lo <= d < hi and f]; lag = [v for d, (v, f) in spread.items() if lo <= d < hi and not f]
        ok = bool(lead and lag) and mean(lead) >= mean(lag) + 0.01
        summary["C2"][pname] = {"days_lead": len(lead), "days_not": len(lag), "elec_minus_non_60_lead": mean(lead), "elec_minus_non_60_not": mean(lag), "pass": ok}; c2p.append(ok)
    decision["C2"] = "supported" if all(c2p) else "not_supported"
    summary["C2"]["classified_stocks"] = sum(1 for c in (info or {}) if is_elec(c))

    # 只列數字：美股感冒、台股地震
    sp = yahoo["^GSPC"]; spd = [x[0] for x in sp]; spv = [x[1] for x in sp]; eps = []; i = 0; pk = 0
    while i < len(spv):
        if spv[i] >= spv[pk]:
            pk = i
        elif spv[i] / spv[pk] - 1 <= -0.10 and spd[pk] >= D(2006, 1, 1):
            j = i
            while j + 1 < len(spv) and spv[j + 1] < spv[pk]:
                j += 1
            lo_i = min(range(pk, j + 1), key=lambda k: spv[k])
            w = [tri[d] for d in sorted(tri) if spd[pk] <= d <= spd[lo_i] + dt.timedelta(days=3)]
            tw_dd = min(x / max(w[:k + 1]) - 1 for k, x in enumerate(w)) if w else None
            eps.append({"spx_peak": spd[pk].isoformat(), "spx_trough": spd[lo_i].isoformat(), "spx_dd": spv[lo_i] / spv[pk] - 1, "taiex_dd_same_window": tw_dd})
            i = j + 1; pk = i if i < len(spv) else pk
            continue
        i += 1
    summary["facts"]["spx_corrections"] = eps
    corr = {}
    for s in ("^GSPC", "^IXIC", "^SOX"):
        av = Avail(yahoo[s], 1); xs, ys = [], []
        for k in range(1, n):
            a = av.upto(days[k]); b = av.upto(days[k - 1])
            if a >= 2 and a != b:
                xs.append(av.v[a - 1] / av.v[a - 2] - 1); ys.append(tv[k] / tv[k - 1] - 1)
        corr[s] = float(np.corrcoef(xs, ys)[0, 1])
    summary["facts"]["corr_tw_t_vs_us_t_minus_1"] = corr
    summary["decision"] = decision
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print(json.dumps({"decision": decision, "A": {k: summary["A"]["A"][k] for k in ("2006-2015", "2016-")}, "C1": {k: summary["C1"][k]["pass"] for k in ("2006-2015", "2016-")}, "C2": {k: summary["C2"][k] for k in ("2006-2015", "2016-")}, "corr": corr}, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main(*sys.argv[1:6])
