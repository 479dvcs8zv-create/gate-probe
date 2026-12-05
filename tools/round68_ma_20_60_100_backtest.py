#!/usr/bin/env python3
"""第 68 輪：20、60、100 均線哪一條比較好用？（週線、日線各三條，一起比）
擁有者 2026-12-05 21:50「回測20.60.100 那個好」。規則在看結果前寫定（REGISTERED_AT）。
「20.60.100」沒說是日線還是週線，所以兩種都比：週線 20／60／100 週，日線 20／60／100 日。

用法：python3 -I tools/round68_ma_20_60_100_backtest.py <加權指數（FinMind TAIEX）資料夾> <報酬指數資料夾,...> <中繼 cross_market_snapshot.json> <輸出資料夾>

一、定義（和第 67 輪相同）
- 均線用加權股價指數；週線用每週最後一個交易日的收盤，日線用每天收盤。收盤 > 均線＝在上方（多頭）。
- 報酬用加權報酬指數（含股利，2006-01～2026-11-27）。收盤後才知道，下一個交易日收盤才換；在下方時拿現金（報酬 0）；每次換扣 0.2%。
  週線每週檢查一次，日線每天檢查一次。
- 分 2006–2015、2016–2026-11。100 週均線要 100 週資料，2006 年初不夠的期間不算（照實列出起算日）。

二、每條均線算的東西
- 風險分辨力：每週最後一天看「在上方／下方」，之後 13 週內再跌一成的機率；下方 ÷ 上方的倍數。之後 13 週平均報酬（上方 − 下方）。
- 照著做：年化報酬（扣成本）、最大跌幅、每年換幾次、在市場的時間；和一直持有比。

三、事先寫定的「好」
- 一條均線「值得用」＝兩段都「最大跌幅 ≤ 一直持有的 2/3」而且「年化報酬（扣成本）不比一直持有少超過 1 個百分點」。
- 「哪一條最好」＝兩段的「年化報酬 ÷ 最大跌幅（絕對值）」排名平均最前面的那條（同分看每年換手次數少的）。這是排名，不代表它值得用。
- 風險分辨力另外排：兩段「下方再跌一成機率 ÷ 上方」的較小值最高的那條。

四、只列數字：連續 2 次（週線 2 週、日線 2 天）都在同一邊才換。

五、網站怎麼用（事先寫定）
- 有「值得用」的 → 大盤數字區列出那條均線和歷史數字，仍不改任何持股建議。
- 沒有 → 只把三條均線的數值和距離列在大盤數字區（不說多空）。網站要擁有者看過、同意後才改。
"""
import datetime as dt
import json
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from round53_macro_tail_backtest import load_return_index  # noqa: E402
from round61_us_sector_tw_group_backtest import load_tw  # noqa: E402
from round67_20week_ma_backtest import simulate, weekly  # noqa: E402

REGISTERED_AT = "2026-12-05 21:51 台北"
D = dt.date
PERIODS = (("2006-2015", D(2006, 1, 1), D(2016, 1, 1)), ("2016-", D(2016, 1, 1), D(2100, 1, 1)))


def ma_states(points, n):
    """points：[(日期, 收盤)]（週或日）。回傳 {日期: (收盤, 均線)}。"""
    out = {}; s = 0.0
    vals = [v for _, v in points]
    for i in range(len(points)):
        s += vals[i]
        if i >= n:
            s -= vals[i - n]
        if i >= n - 1:
            out[points[i][0]] = (vals[i], s / n)
    return out


def main(px_folder, tri_folders, relay_path, out):
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    px = load_tw(px_folder)["TAIEX"]; tri = load_return_index(tri_folders)
    days = sorted(d for d in tri if d >= D(2005, 12, 1)); tv = [tri[d] for d in days]; di = {d: i for i, d in enumerate(days)}
    wk = weekly(px); dl = sorted(px.items()); wk_ends = [e for e, _ in wk]
    cands = {f"{n}週": ma_states(wk, n) for n in (20, 60, 100)}
    cands.update({f"{n}日": ma_states(dl, n) for n in (20, 60, 100)})
    hold = [1] * len(days)

    def build_pos(states, confirm=False, lag=2):
        pts = sorted((di[d], d) for d in states if d in di)
        pos = [None] * len(days); j = -1; cur = None; last = None
        for i in range(len(days)):
            while j + 1 < len(pts) and pts[j + 1][0] <= i - lag:
                j += 1; c, m = states[pts[j][1]]; a = 1 if c > m else 0
                if not confirm or a == last:
                    cur = a
                last = a
            pos[i] = cur
        return pos

    summary = {"registeredAt": REGISTERED_AT, "first": days[0].isoformat(), "last": days[-1].isoformat(), "candidates": {}, "hold": {}}
    for pname, lo, hi in PERIODS:
        summary["hold"][pname] = simulate(days, tv, hold, lo, hi)
    for name, st in cands.items():
        pos = build_pos(st); pos2 = build_pos(st, confirm=True); row = {}
        for pname, lo, hi in PERIODS:
            # 風險分辨力：每週最後一天的狀態（日線用當天的狀態）
            grp = {1: [], 0: []}; first = None
            for e in wk_ends:
                if not (lo <= e < hi) or e not in di or e not in st:
                    continue
                i = di[e] + 1
                if i + 65 >= len(days):
                    continue
                first = first or e
                c, m = st[e]; a = 1 if c > m else 0; base = tv[i]
                grp[a].append((tv[i + 65] / base - 1, min(tv[i + 1:i + 66]) / base - 1 <= -0.10))
            r = {}
            for a, k in ((1, "above"), (0, "below")):
                g = grp[a]
                r[k] = {"weeks": len(g), "fwd13": statistics.fmean(x for x, _ in g) if g else None, "pDd10": statistics.fmean(1.0 if y else 0.0 for _, y in g) if g else None}
            r["ddRatio"] = r["below"]["pDd10"] / r["above"]["pDd10"] if r["above"]["pDd10"] else None
            # 照著做：只在均線算得出來的日子比較（一直持有也用同一段）
            start = next((d for d in days if d >= lo and pos[di[d]] is not None), None)
            lo2 = max(lo, start) if start else lo
            s = simulate(days, tv, pos, lo2, hi); h = simulate(days, tv, hold, lo2, hi); s2 = simulate(days, tv, pos2, lo2, hi)
            r.update({"from": lo2.isoformat(), "firstWeek": first.isoformat() if first else None, "strategy": s, "hold": h, "confirm2": {k: s2[k] for k in ("cagr", "mdd", "switchesPerYear", "inMarket")},
                      "mddRatio": s["mdd"] / h["mdd"], "cagrDiff": s["cagr"] - h["cagr"], "calmar": s["cagr"] / abs(s["mdd"])})
            row[pname] = r
        row["worthUsing"] = all(row[p]["mddRatio"] <= 2 / 3 and row[p]["cagrDiff"] >= -0.01 for p, _, _ in PERIODS)
        summary["candidates"][name] = row
    names = list(cands)
    rank = {}
    for p, _, _ in PERIODS:
        order = sorted(names, key=lambda n: -summary["candidates"][n][p]["calmar"])
        for k, n in enumerate(order):
            rank.setdefault(n, []).append(k + 1)
    best = sorted(names, key=lambda n: (statistics.fmean(rank[n]), statistics.fmean(summary["candidates"][n][p]["strategy"]["switchesPerYear"] for p, _, _ in PERIODS)))
    risk = sorted(names, key=lambda n: -min(summary["candidates"][n][p]["ddRatio"] or 0 for p, _, _ in PERIODS))
    summary["ranking"] = {"byCalmar": [{"name": n, "avgRank": statistics.fmean(rank[n])} for n in best], "byRiskRatio": risk,
                          "worthUsing": [n for n in names if summary["candidates"][n]["worthUsing"]]}
    # 現在
    try:
        relay = json.loads(Path(relay_path).read_text())
        hist = {D.fromisoformat(r["date"]): float(r["value"]) for r in relay["markets"]["TWSE_TAIEX"]["history"]}
        merged = {**px, **hist}; w2 = weekly(merged); d2 = sorted(merged.items()); now = {}
        for n in (20, 60, 100):
            for unit, pts in (("週", w2), ("日", d2)):
                st = ma_states(pts, n); e = max(st); c, m = st[e]
                now[f"{n}{unit}"] = {"date": e.isoformat(), "close": c, "ma": m, "distancePct": (c / m - 1) * 100, "above": c > m}
        summary["latest"] = now
    except Exception as ex:  # noqa: BLE001
        summary["latest"] = {"error": str(ex)[:120]}
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print(json.dumps({"ranking": summary["ranking"]}, ensure_ascii=False))


if __name__ == "__main__":
    main(*sys.argv[1:5])
