#!/usr/bin/env python3
"""第 67 輪：加權指數的 20 週均線能不能判斷多空？
擁有者 2026-12-05 20:48「幫我驗證20週這條均線 有辦法判斷多空」。規則在看結果前寫定（REGISTERED_AT）。

用法：python3 -I tools/round67_20week_ma_backtest.py <加權指數（FinMind TAIEX）資料夾> <報酬指數資料夾,...> <中繼 cross_market_snapshot.json> <輸出資料夾>

一、資料與定義（事先寫定）
- 均線用加權股價指數（大家看到的那條）：每週最後一個交易日的收盤＝週收盤；20 週均線＝最近 20 個週收盤的平均（含本週）。
- 多頭＝週收盤 > 20 週均線；空頭＝週收盤 ≤ 20 週均線。這週最後一天收盤後才知道。
- 報酬用加權報酬指數（含股利，2006-01～2026-11-27），才公平。
- 進出：訊號週最後一天收盤後才知道，下一個交易日收盤才換部位（保守，不用當天收盤）。空頭時拿現金（報酬 0，保守）。
  每次換部位扣 0.2%（手續費＋ETF 交易稅的約略值）。
- 分 2006–2015、2016–2026-11 兩段。

二、問題 1「判斷多空」：多頭週和空頭週，之後的表現有沒有不同
- 每週（訊號週）：從下一個交易日收盤起，之後 13 週（約一季）的報酬，以及這 13 週內有沒有再跌一成。
- 兩段都「多頭週之後 13 週平均報酬 > 空頭週」而且「空頭週之後再跌一成的機率 ≥ 多頭週的 1.5 倍」→ 支持；只有一段 → 部分支持；都沒有 → 不支持。
- 注意：每週都算一次、前後重疊，獨立事件數會比週數少很多（另外列出空頭段數）。

三、問題 2「照著做」：多頭時持有、空頭時拿現金，和一直持有比
- 2a 避開大跌：兩段的最大跌幅都 ≤ 一直持有的 2/3 → 支持。
- 2b 報酬：兩段的年化報酬（扣成本後）都 ≥ 一直持有 → 支持；否則列出少多少。
- 也列：在市場內的時間比例、每年換幾次、波動。

四、只列數字（不是事先寫的判斷）
- 連續 2 週確認才換；加減 2% 緩衝帶；均線往上才算多頭；用訊號當天收盤就換（做不到，看差多少）；現金有 1% 年利率。

五、網站怎麼用（事先寫定）
- 問題 1 支持 → 「目前階段」加一行：20 週均線位置（多頭／空頭）和歷史上兩種狀態之後一季的數字。
- 不支持 → 只列 20 週均線的數值和距離，不說多空。
- 問題 2 不管結果，都不改任何持股建議；結果只寫進 gate-probe，網站要擁有者看過、同意後才改。
"""
import datetime as dt
import glob
import json
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from round53_macro_tail_backtest import load_return_index  # noqa: E402
from round61_us_sector_tw_group_backtest import load_tw  # noqa: E402

REGISTERED_AT = "2026-12-05 20:49 台北"
D = dt.date
PERIODS = (("2006-2015", D(2006, 1, 1), D(2016, 1, 1)), ("2016-", D(2016, 1, 1), D(2100, 1, 1)))
COST = 0.002


def weekly(series):
    """[(週最後一天, 收盤)]。"""
    out = {}
    for d, v in sorted(series.items()):
        out[d.isocalendar()[:2]] = (d, v)
    return sorted(out.values())


def signals(weeks, n=20):
    """{週最後一天: (收盤, 20 週均線, 均線比上週)}。"""
    res = {}
    for i in range(n - 1, len(weeks)):
        ma = statistics.fmean(v for _, v in weeks[i - n + 1:i + 1])
        prev = statistics.fmean(v for _, v in weeks[i - n:i]) if i >= n else None
        res[weeks[i][0]] = (weeks[i][1], ma, None if prev is None else ma - prev)
    return res


def simulate(days, tv, pos, lo, hi, cash_rate=0.0):
    """pos[i]＝第 i 天報酬（i−1 收盤→i 收盤）時的部位（1 或 0）。回傳年化、最大跌幅、波動、在市場比例、每年換手次數。"""
    idx = [i for i in range(1, len(days)) if lo <= days[i] < hi and pos[i] is not None]
    if not idx:
        return None
    v, peak, mdd, rets, switches, inmkt, prev = 1.0, 1.0, 0.0, [], 0, 0, pos[idx[0]]
    for i in idx:
        r = tv[i] / tv[i - 1] - 1 if pos[i] == 1 else cash_rate / 250
        if pos[i] != prev:
            r -= COST; switches += 1
        prev = pos[i]; inmkt += pos[i]
        v *= 1 + r; rets.append(r); peak = max(peak, v); mdd = min(mdd, v / peak - 1)
    years = len(idx) / 250
    return {"cagr": v ** (1 / years) - 1, "mdd": mdd, "vol": statistics.pstdev(rets) * 250 ** 0.5, "inMarket": inmkt / len(idx),
            "switchesPerYear": switches / years, "days": len(idx)}


def main(px_folder, tri_folders, relay_path, out):
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    px = load_tw(px_folder)["TAIEX"]; tri = load_return_index(tri_folders)
    weeks = weekly(px); sig = signals(weeks)
    days = sorted(d for d in tri if d >= D(2005, 12, 1)); tv = [tri[d] for d in days]; di = {d: i for i, d in enumerate(days)}
    wk_ends = sorted(sig)

    def build_pos(rule, lag=2):
        """rule(週最後一天) → 1／0／None。第 i 天的部位＝最近一個 idx(週末) ≤ i−lag 的訊號（lag 2＝隔天收盤才換）。"""
        ends = [(di[e], k, e) for k, e in enumerate(wk_ends) if e in di]
        pos = [None] * len(days); j = -1; cur = None
        for i in range(len(days)):
            while j + 1 < len(ends) and ends[j + 1][0] <= i - lag:
                j += 1; v = rule(ends[j][2], ends[j][1])
                cur = v if v is not None else cur
            pos[i] = cur
        return pos

    above = lambda e, k: 1 if sig[e][0] > sig[e][1] else 0
    def confirm2(e, k):
        if k < 1:
            return None
        a, b = above(e, k), above(wk_ends[k - 1], k - 1)
        return a if a == b else None  # 連續兩週一樣才換，否則維持
    band = lambda e, k: 1 if sig[e][0] > sig[e][1] * 1.02 else 0 if sig[e][0] < sig[e][1] * 0.98 else None
    slope = lambda e, k: 1 if sig[e][0] > sig[e][1] and (sig[e][2] or 0) > 0 else 0
    variants = {"main": build_pos(above), "confirm2": build_pos(confirm2), "band2pct": build_pos(band), "slopeUp": build_pos(slope), "sameClose": build_pos(above, lag=1)}
    hold = [1] * len(days)

    summary = {"registeredAt": REGISTERED_AT, "first": days[0].isoformat(), "last": days[-1].isoformat(), "q1": {}, "q2": {}, "variants": {}, "checks": {}}
    # 問題 1
    q1ok = []
    for pname, lo, hi in PERIODS:
        grp = {1: [], 0: []}; spells = {1: 0, 0: 0}; prev = None
        for e in wk_ends:
            if not (lo <= e < hi) or e not in di:
                continue
            i = di[e] + 1
            if i + 65 >= len(days):
                continue
            a = above(e, None); base = tv[i]
            fwd = tv[i + 65] / base - 1; dd = min(tv[i + 1:i + 66]) / base - 1 <= -0.10
            grp[a].append((fwd, dd))
            if a != prev:
                spells[a] += 1
            prev = a
        st = {}
        for a, name in ((1, "bull"), (0, "bear")):
            g = grp[a]
            st[name] = {"weeks": len(g), "spells": spells[a], "fwd13": statistics.fmean(x for x, _ in g), "pDd10": statistics.fmean(1.0 if y else 0.0 for _, y in g),
                        "fwd13Median": statistics.median(x for x, _ in g), "fwd13PosShare": statistics.fmean(1.0 if x > 0 else 0.0 for x, _ in g)}
        summary["q1"][pname] = st
        q1ok.append(st["bull"]["fwd13"] > st["bear"]["fwd13"] and st["bear"]["pDd10"] >= 1.5 * st["bull"]["pDd10"])
    # 問題 2
    q2a, q2b = [], []
    for pname, lo, hi in PERIODS:
        s = simulate(days, tv, variants["main"], lo, hi); h = simulate(days, tv, hold, lo, hi)
        summary["q2"][pname] = {"strategy": s, "hold": h, "mddRatio": s["mdd"] / h["mdd"], "cagrDiff": s["cagr"] - h["cagr"]}
        q2a.append(s["mdd"] / h["mdd"] <= 2 / 3); q2b.append(s["cagr"] >= h["cagr"])
        for vname, pos in variants.items():
            if vname == "main":
                continue
            v = simulate(days, tv, pos, lo, hi)
            summary["variants"].setdefault(vname, {})[pname] = {"cagr": v["cagr"], "mdd": v["mdd"], "switchesPerYear": v["switchesPerYear"], "inMarket": v["inMarket"]}
        c1 = simulate(days, tv, variants["main"], lo, hi, cash_rate=0.01)
        summary["variants"].setdefault("cash1pct", {})[pname] = {"cagr": c1["cagr"], "mdd": c1["mdd"]}
    dec = lambda v: "supported" if all(v) else "partial" if any(v) else "not_supported"
    summary["checks"] = {"q1": q1ok, "q2a": q2a, "q2b": q2b}
    summary["decision"] = {"q1": dec(q1ok), "q2a_drawdown": dec(q2a), "q2b_return": dec(q2b)}
    # 現在（用中繼站的證交所官方收盤，含 12/03、12/04）
    try:
        relay = json.loads(Path(relay_path).read_text())
        hist = {D.fromisoformat(r["date"]): float(r["value"]) for r in relay["markets"]["TWSE_TAIEX"]["history"]}
        merged = {**{d: v for d, v in px.items() if d >= D(2025, 1, 1)}, **hist}
        wk = weekly(merged); sg = signals(wk); e = max(sg); c, ma, sl = sg[e]
        last5 = [{"week": x.isoformat(), "close": sg[x][0], "ma20w": sg[x][1], "above": sg[x][0] > sg[x][1]} for x in sorted(sg)[-6:]]
        summary["latest"] = {"weekEnd": e.isoformat(), "close": c, "ma20w": ma, "distancePct": (c / ma - 1) * 100, "maSlope": sl, "state": "多頭" if c > ma else "空頭", "recent": last5}
    except Exception as ex:  # noqa: BLE001
        summary["latest"] = {"error": str(ex)[:120]}
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print(json.dumps({"decision": summary["decision"], "q1": summary["q1"], "q2": {p: {"mddRatio": v["mddRatio"], "cagrDiff": v["cagrDiff"]} for p, v in summary["q2"].items()}, "latest": summary["latest"]}, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main(*sys.argv[1:5])
