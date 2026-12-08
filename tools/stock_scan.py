#!/usr/bin/env python3
"""獨立選股搜尋器：對最新交易日的全部上市櫃普通股套用擁有者 2026-10-26 核准的規則（門檻不改）。

用法：python3 -I tools/stock_scan.py <股價資料夾> <營收 revenue.csv.gz> <輸出 latest.json> [名稱 names.json] [集保 raw 資料夾] [股利 dividends.csv.gz] [EPS eps.csv.gz]

規則（與 round33／34／35 回測同一套程式：load、signals、revenue_index，價格一律用還原除權息價）
- 技術過：不是「連續超過 5 個交易日收在 60 日線下，而且 60 日線比前一天低」。需 66 筆。
- 均線強弱：5／10／20／60 日線各計分（收盤在線上且線上彎 +1、在線下且線下彎 −1、其他 0），加總。需 61 筆。
- 技術強＝技術過且均線強弱 ≥ +3。
- 營收成長：最近 3 個已公布月份營收年增率平均 > 10%；M 月營收從 M＋1 月 11 日起才可用；最新可用月份超過 75 天就不判斷。
- 均線排列強：MA5、MA10 都在 MA20 與 MA120 之上。需 120 筆。
- 出場提示：收盤跌破 20 日線（還原價）。需 21 筆。
- 判斷：技術不過 → 避開；技術強＋營收成長＋排列強 → 可進場；任何一項已知不符 → 觀望；
  其餘缺資料 → 不判斷（缺資料不當成過）。
- 只評最新交易日有成交的股票；最新交易日沒成交的列為「不判斷」並註明。
- 籌碼參考（擁有者 2026-12-08 17:29「千張大戶增加、百張以下散戶減少」）：集保股權分散表每週一份，
  千張大戶＝分級 15（1,000,001 股以上）占比，百張以下＝分級 1～9（100,000 股以下）占比合計；
  和前一週、4 週前比。只當參考與篩選，不影響判斷（新條件要先回測、擁有者同意才能加進規則；第 40 輪一年資料看不出穩定差別）。
- 成交量參考（擁有者 2026-12-08 17:38「每日成交張數破千」）：最新一天張數、近 20 日平均張數、近 20 日最少一天的張數；只供篩選。
- 配息率參考（擁有者 2026-12-08 19:36「所有個股 近五年的配息率」）：每個會計年度的現金股利（盈餘＋公積發放的現金）÷ 當年度 EPS（第 4 季累計）。
  股利依「股利所屬期間」的年度歸屬（季配、半年配加總）；同一檔同一除息日只算最新一次公告；所屬期間寫「不適用」的用除息年減 1。
  五年平均＝五年現金股利合計 ÷ 五年 EPS 合計（五年 EPS 都要有）。只供參考與排序，不影響判斷。
- 另附流動性欄位（收盤、前 20 日平均成交金額），回測的合格門檻是收盤 ≥ 10、均額 ≥ 1,000 萬；只供頁面篩選，不影響判斷。
"""
import datetime as dt
import gzip
import csv
import json
import math
import os
import re
import sys
import tempfile
from bisect import bisect_right
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from stock_signal_backtest import load, signals  # noqa: E402
from round33_backtest import revenue_index  # noqa: E402

D = dt.date
TPE = dt.timezone(dt.timedelta(hours=8))


def recent_folder(folder, years_back=2):
    """只連結最近幾年的年度檔（還原只需要連續的報酬，均線最長 120 日），加快載入。"""
    folder = Path(folder).resolve()
    years = sorted({int(p.name.split("-")[1][:4]) for p in folder.glob("t*-[0-9][0-9][0-9][0-9].csv.gz")})
    keep = [y for y in years if y >= years[-1] - years_back]
    tmp = Path(tempfile.mkdtemp(prefix="scan-prices-"))
    for p in folder.iterdir():
        name = p.name
        if name.endswith(".csv.gz") and name[:4] in ("twse", "tpex") and name[5:9].isdigit():
            if int(name[5:9]) not in keep:
                continue
        os.symlink(p, tmp / name)
    return tmp


def raw_revenue(path):
    """{(market, code): {month: yoy}}，給頁面顯示最近 3 個月的年增率。"""
    by = {}
    with gzip.open(path, "rt", newline="") as f:
        for r in csv.DictReader(f):
            try:
                yoy = float(r["yoy_pct"])
            except ValueError:
                continue
            m = "twse" if r["market"] == "sii" else "tpex"
            by.setdefault((m, r["code"]), {})[r["month"]] = yoy
    return by


def month_available(month):
    y, m = int(month[:4]), int(month[5:])
    return D(y + (m == 12), m % 12 + 1, 11)


def ma_at(adj, k, i):
    return float(np.mean(adj[i + 1 - k:i + 1])) if i + 1 - k >= 0 else None


def tech_score(adj):
    """均線強弱與技術題，邏輯同 signals()；均線直接取視窗平均、比較時容許 1e-9 的相對誤差，
    避免股價持平時（線不升不降）因浮點誤差被誤算成上彎或下彎。"""
    n = len(adj); i = n - 1
    tol = 1e-9 * float(adj[i])
    gt = lambda a, b: a - b > tol  # noqa: E731
    score = None
    if i >= 60:
        score = 0
        for k in (5, 10, 20, 60):
            m, pm = ma_at(adj, k, i), ma_at(adj, k, i - 1)
            score += 1 if gt(adj[i], m) and gt(m, pm) else -1 if gt(m, adj[i]) and gt(pm, m) else 0
    tech = None
    if i >= 65:
        below = 0
        for j in range(59, n):
            below = below + 1 if gt(ma_at(adj, 60, j), adj[j]) else 0
        falling = gt(ma_at(adj, 60, i - 1), ma_at(adj, 60, i))
        tech = not (below > 5 and falling)
    return score, tech


def evaluate(rows, rv, rv_raw, asof):
    """一檔股票在最後一筆的結果。rows 依日期排序（load 的格式）。"""
    dates, close, adj, _score, _tech, rsi, val20 = signals(rows)
    n = len(rows)
    i = n - 1
    adj = adj / adj[i]  # 以最新一天為 1，數值大小一致

    def ma(k):
        return ma_at(adj, k, i)

    def gt(a, b):
        return a - b > 1e-9

    out = {"date": str(dates[i]), "close": round(float(close[i]), 2), "n": n,
           "val20": round(float(val20[i]) / 1e6, 1)}  # 百萬元
    # 技術
    s, t = tech_score(adj)
    out["tech_pass"] = t
    out["score"] = s
    strong = None if t is None or s is None else (t and s >= 3)
    if t is False:
        strong = False
    elif t is True and s is not None and s < 3:
        strong = False
    out["tech_strong"] = strong
    # 均線
    m5, m10, m20, m120 = ma(5), ma(10), ma(20), ma(120)
    out["ma"] = {k: (None if v is None else round(float(v) * close[i], 2)) for k, v in (("5", m5), ("10", m10), ("20", m20), ("120", m120))}
    out["align_strong"] = None if m120 is None else bool(gt(m5, m20) and gt(m10, m20) and gt(m5, m120) and gt(m10, m120))
    out["below_ma20"] = None if m20 is None else bool(gt(m20, adj[i]))
    # 營收
    rvd = [x[0] for x in rv]
    j = bisect_right(rvd, asof) - 1
    growth = None; avg3 = None; months = []
    if j >= 0 and (asof - rv[j][0]).days <= 75:
        avg3 = round(rv[j][1], 2)
        growth = avg3 > 10
        av = rv[j][0]
        last_m = f"{av.year if av.month > 1 else av.year - 1}-{(av.month - 2) % 12 + 1:02d}"
        y, m = int(last_m[:4]), int(last_m[5:])
        for k in range(3):
            mm = f"{y if m - k > 0 else y - 1}-{(m - k - 1) % 12 + 1:02d}"
            months.append([mm, rv_raw.get(mm)])
    elif j >= 0:
        out["rev_note"] = f"最新可用營收已超過 75 天（{rv[j][0]} 起可用）"
    else:
        out["rev_note"] = "營收資料不足 3 個連續月份"
    out["rev_growth"] = growth
    out["rev_avg3"] = avg3
    out["rev_months"] = months
    # 判斷
    if t is False:
        v = "avoid"
    elif strong is False or growth is False or out["align_strong"] is False:
        v = "watch"
    elif strong and growth and out["align_strong"]:
        v = "entry"
    else:
        v = "na"
    out["verdict"] = v
    return out


def volume_index(folder):
    """{code: [(date, 張數)]}：最近年度檔的每日成交股數換成張（1 張＝1,000 股），只留有成交的日子。"""
    out = {}
    files = sorted(Path(folder).glob("t*-[0-9][0-9][0-9][0-9].csv.gz"))
    for p in files:
        with gzip.open(p, "rt", newline="") as f:
            for r in csv.DictReader(f):
                try:
                    v = float(r["volume"] or 0); c = float(r["close"])
                except ValueError:
                    continue
                if c > 0:
                    out.setdefault(r["code"], []).append((r["date"], v / 1000))
    for v in out.values():
        v.sort()
    return out


def payout_index(div_path, eps_path, today):
    """{code: {...}}：最近 5 個完整會計年度的現金股利、EPS、配息率。"""
    if not div_path or not eps_path or not Path(div_path).exists() or not Path(eps_path).exists():
        return {}, []
    roc = today.year - 1911
    last = roc - 1 if today >= D(today.year, 9, 1) else roc - 2  # 前一年度的股利通常 8 月底前都已公告
    years = list(range(last - 4, last + 1))
    eps = {}
    with gzip.open(eps_path, "rt", newline="") as f:
        for r in csv.DictReader(f):
            if r["season"] in ("4", "04") and int(r["roc_year"]) in years:
                try:
                    eps[(r["code"], int(r["roc_year"]))] = float(r["eps_ytd"])
                except ValueError:
                    pass
    pays = {}  # (code, 除息日或期間) -> (公告日, 年度, 現金)
    with gzip.open(div_path, "rt", newline="") as f:
        for r in csv.DictReader(f):
            cash = float(r["cash_earnings"]) + float(r["cash_reserve"])
            if cash <= 0:
                continue
            m = re.search(r"(\d+)年", r["period"])
            ex = r["ex_div_date"].strip()
            if m:
                y = int(m.group(1))
            elif re.match(r"\d+/", ex):
                y = int(ex.split("/")[0]) - 1
            else:
                continue
            key = (r["code"], ex or r["period"])
            if key not in pays or r["ann_date"] >= pays[key][0]:
                pays[key] = (r["ann_date"], y, cash)
    cash = {}
    for (code, _), (_, y, c) in pays.items():
        if y in years:
            cash[(code, y)] = cash.get((code, y), 0.0) + c
    out = {}
    for code in {k[0] for k in eps} | {k[0] for k in cash}:
        rows = []
        for y in years:
            e = eps.get((code, y)); c = round(cash.get((code, y), 0.0), 4)
            ratio = round(c / e * 100, 1) if e is not None and e > 0 else None
            rows.append([y + 1911, c, e, ratio])
        es = [r[2] for r in rows]
        avg = None
        if all(e is not None for e in es) and sum(es) > 0:
            avg = round(sum(r[1] for r in rows) / sum(es) * 100, 1)
        out[code] = {"years": rows, "avg5": avg, "paid_years": sum(1 for r in rows if r[1] > 0)}
    return out, [y + 1911 for y in years]


def tdcc_index(folder):
    """{code: {...}}：最新一週與前一週、4 週前的千張大戶、百張以下占比（%）。"""
    files = sorted(Path(folder).glob("[0-9]" * 8 + ".csv.gz")) if folder and Path(folder).exists() else []
    if not files:
        return {}, None

    def read(p):
        big, small = {}, {}
        with gzip.open(p, "rt", encoding="utf-8-sig", newline="") as f:
            for r in csv.reader(f):
                if len(r) < 6 or not r[2].strip().isdigit():
                    continue
                code, lv = r[1].strip(), int(r[2])
                try:
                    pct = float(r[5])
                except ValueError:
                    continue
                if lv == 15:
                    big[code] = pct
                elif 1 <= lv <= 9:
                    small[code] = small.get(code, 0.0) + pct
        return big, small
    weeks = [read(p) for p in files[-5:]]
    dates = [p.name[:8] for p in files[-5:]]
    out = {}
    big0, small0 = weeks[-1]
    for code in big0:
        if code not in small0:
            continue
        r = {"date": dates[-1], "big": round(big0[code], 2), "small": round(small0[code], 2)}
        for tag, k in (("1w", 2), ("4w", 5)):
            if len(weeks) >= k and code in weeks[-k][0] and code in weeks[-k][1]:
                r["big_" + tag] = round(big0[code] - weeks[-k][0][code], 2)
                r["small_" + tag] = round(small0[code] - weeks[-k][1][code], 2)
        if "big_1w" in r:
            r["conc"] = r["big_1w"] > 0 and r["small_1w"] < 0
        out[code] = r
    return out, dates[-1]


def main(price_folder, revenue_path, out_path, names_path=None, tdcc_folder=None, div_path=None, eps_path=None):
    tmp = recent_folder(price_folder)
    series, stats = load(tmp)
    rev = revenue_index(revenue_path)
    rraw = raw_revenue(revenue_path)
    names = {}
    if names_path and Path(names_path).exists():
        names = json.loads(Path(names_path).read_text(encoding="utf-8"))
    tdcc, tdcc_date = tdcc_index(tdcc_folder)
    vols = volume_index(tmp)
    cal = sorted({d for rows in series.values() for d, *_ in rows})
    latest = cal[-1]
    payout, payout_years = payout_index(div_path, eps_path, latest)
    recent = set(cal[-10:])
    stocks = []
    counts = {"entry": 0, "avoid": 0, "watch": 0, "na": 0}
    stale = 0
    for (market, code), rows in sorted(series.items(), key=lambda kv: kv[0][1]):
        if rows[-1][0] not in recent:
            continue  # 近 10 個交易日都沒成交（多半已下市或長期停牌），不列
        r = evaluate(rows, rev.get((market, code), []), rraw.get((market, code), {}), latest)
        if rows[-1][0] != latest:
            r["verdict"] = "na"; r["note"] = f"最新交易日 {latest} 無成交，資料停在 {rows[-1][0]}"
            stale += 1
        r["code"] = code; r["market"] = market; r["name"] = names.get(code, "")
        r["chips"] = tdcc.get(code)
        r["payout"] = payout.get(code)
        vv = vols.get(code, [])
        if vv and vv[-1][0] == r["date"]:
            last20 = [x[1] for x in vv[-20:]]
            r["vol"] = round(vv[-1][1])  # 最新交易日成交張數
            r["vol20"] = round(sum(last20) / len(last20)) if len(last20) == 20 else None
            r["vol20min"] = round(min(last20)) if len(last20) == 20 else None
        counts[r["verdict"]] += 1
        stocks.append(r)
    na_detail = {
        "tech": sum(1 for s in stocks if s["tech_pass"] is None),
        "revenue": sum(1 for s in stocks if s["rev_growth"] is None),
        "align": sum(1 for s in stocks if s["align_strong"] is None),
        "stale_price": stale,
    }
    rev_months = sorted({m for v in rraw.values() for m in v})
    doc = {
        "generated_at": dt.datetime.now(TPE).isoformat(timespec="minutes"),
        "price_date": str(latest),
        "revenue_latest_month": rev_months[-1] if rev_months else None,
        "tdcc_date": tdcc_date,
        "payout_years": payout_years,
        "rules_version": "2026-10-26",
        "counts": counts,
        "na_detail": na_detail,
        "total": len(stocks),
        "load_stats": stats,
        "stocks": stocks,
    }
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    Path(out_path).write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(json.dumps({k: doc[k] for k in ("price_date", "revenue_latest_month", "counts", "na_detail", "total")}, ensure_ascii=False))


if __name__ == "__main__":
    main(*sys.argv[1:])
