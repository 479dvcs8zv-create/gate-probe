#!/usr/bin/env python3
"""台股資金流向（網站 v269「台股資金流向」區的資料）。擁有者 2026-12-02 19:04「台股資金流向區 列出我在看一下」。

用法：python3 -I tools/build_fund_flow.py <輸出資料夾，例如 exports/fund-flow>

- 來源（都是證交所公開資料，不用金鑰）：
  每月交易日 FMTQIK；每天三大法人買賣超日報 T86（股數）；每天收盤行情 MI_INDEX（個股收盤、類股指數）。產業分類用 FinMind TaiwanStockInfo。
- 外資＝外陸資（不含外資自營商）＋外資自營商；投信。金額＝買賣超股數 × 當天收盤價（億元）。只有上市。
- 每天算好的明細存在 <輸出>/days/YYYYMMDD.json，下次只補缺的日子；只留最近 30 個交易日。
- 只描述資金去了哪裡，不做預測。歷史關係見第 62、63 輪。
"""
import datetime as dt
import json
import sys
import time
import urllib.request
from collections import defaultdict
from pathlib import Path

D = dt.date
UA = "Mozilla/5.0 (gate-probe fund-flow)"
TZ = dt.timezone(dt.timedelta(hours=8))
GROUPS = [  # (id, 名稱, 類型, 產業分類, 類股指數)
    ("semi", "半導體", "electronics", ["半導體業"], "半導體類指數"),
    ("parts", "電子零組件", "electronics", ["電子零組件業"], "電子零組件類指數"),
    ("computer", "電腦及週邊", "electronics", ["電腦及週邊設備業"], "電腦及週邊設備類指數"),
    ("opto", "光電", "electronics", ["光電業"], "光電類指數"),
    ("otherElec", "其他電子", "electronics", ["其他電子業", "電子通路業", "資訊服務業", "電子工業"], "其他電子類指數"),
    ("comm", "通信網路", "cash", ["通信網路業"], "通信網路類指數"),
    ("fin", "金融保險", "cash", ["金融保險", "金融業"], "金融保險類指數"),
    ("food", "食品", "cash", ["食品工業"], "食品類指數"),
    ("oil", "油電燃氣", "cash", ["油電燃氣業"], "油電燃氣類指數"),
    ("ship", "航運", "other", ["航運業"], "航運類指數"),
    ("etf", "ETF", "other", ["ETF"], None),
    ("oldEcon", "其他傳產", "other", [], None),
]
CAT_TO_GROUP = {c: g[0] for g in GROUPS for c in g[3]}
TAIEX, HIGH_DIV = "發行量加權股價指數", "臺灣高股息指數"


def get(url, tries=3):
    for k in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=40) as r:
                return json.loads(r.read())
        except Exception:
            if k == tries - 1:
                raise
            time.sleep(4)


def num(s):
    s = str(s).replace(",", "").strip()
    return float(s) if s not in ("", "--", "-") else 0.0


def trading_days(today, need=70):
    days = set(); back = 0
    while len(days) < need and back < 8:
        k = today.year * 12 + today.month - 1 - back; y, m = k // 12, k % 12 + 1
        d = get(f"https://www.twse.com.tw/rwd/zh/afterTrading/FMTQIK?date={y}{m:02d}01&response=json"); time.sleep(3)
        for r in d.get("data") or []:
            a, b, c = str(r[0]).split("/")
            days.add(D(int(a) + 1911, int(b), int(c)))
        back += 1
    return sorted(x for x in days if x <= today)


SYN = {"金融業": "金融保險", "其他電子類": "其他電子業", "電子通路類": "電子通路業", "數位雲端類": "數位雲端", "綠能環保類": "綠能環保", "居家生活類": "居家生活",
       "運動休閒類": "運動休閒", "農業科技業": "農業科技", "觀光事業": "觀光餐旅", "化學生技醫療": "生技醫療業"}
NOT_GROUP = {"ETF", "其他", "所有證券", "Index", "大盤", "ETN", "存託憑證", "受益證券", "創新板股票", "創新版股票", "電子工業"}


def build_turnover(day, ind):
    """當天各產業（第 64、65 輪的分類）成交金額（億元），只有上市普通股。"""
    mi = get(f"https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX?date={day:%Y%m%d}&type=ALLBUT0999&response=json"); time.sleep(3)
    if mi.get("stat") != "OK":
        return None, None
    quotes = next((t for t in mi.get("tables") or [] if "每日收盤行情" in (t.get("title") or "")), None)
    if not quotes:
        return None, None
    by = defaultdict(float); counts = defaultdict(int); total = 0.0
    for r in quotes["data"]:
        code = str(r[0]).strip()
        if not (len(code) == 4 and code[0] in "123456789"):
            continue
        v = num(r[4]) / 1e8; total += v
        cat = SYN.get(ind.get(code), ind.get(code))
        if cat and cat not in NOT_GROUP:
            by[cat] += v; counts[cat] += 1
    return {k: round(v, 3) for k, v in by.items() if counts[k] >= 8}, round(total, 3)


def build_day(day):
    ds = day.strftime("%Y%m%d")
    t86 = get(f"https://www.twse.com.tw/rwd/zh/fund/T86?date={ds}&selectType=ALLBUT0999&response=json"); time.sleep(3)
    mi = get(f"https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX?date={ds}&type=ALLBUT0999&response=json"); time.sleep(3)
    if t86.get("stat") != "OK" or mi.get("stat") != "OK":
        return None
    tables = mi.get("tables") or []
    quotes = next((t for t in tables if "每日收盤行情" in (t.get("title") or "")), None)
    idx_t = next((t for t in tables if "價格指數(臺灣證券交易所)" in (t.get("title") or "")), None)
    if not quotes or not idx_t:
        return None
    close = {str(r[0]).strip(): num(r[8]) for r in quotes["data"] if num(r[8]) > 0}
    indices = {str(r[0]).strip(): num(r[1]) for r in idx_t["data"] if num(r[1]) > 0}
    foreign, trust, names = {}, {}, {}
    f = t86.get("fields") or []
    i_f1, i_f2, i_t = f.index("外陸資買賣超股數(不含外資自營商)"), f.index("外資自營商買賣超股數"), f.index("投信買賣超股數")
    for r in t86["data"]:
        code = str(r[0]).strip(); c = close.get(code)
        if not c:
            continue
        fv = (num(r[i_f1]) + num(r[i_f2])) * c / 1e8; tv = num(r[i_t]) * c / 1e8
        if fv:
            foreign[code] = round(fv, 4)
        if tv:
            trust[code] = round(tv, 4)
        if fv or tv:
            names[code] = str(r[1]).strip()
    if TAIEX not in indices:
        return None
    return {"date": day.isoformat(), "foreign": foreign, "trust": trust, "names": names, "indices": indices, "close2330": close.get("2330")}


def industry_map():
    d = get("https://api.finmindtrade.com/api/v4/data?dataset=TaiwanStockInfo")
    cats = defaultdict(list)
    for r in d.get("data") or []:
        if r.get("type") == "twse":
            cats[r["stock_id"]].append(r["industry_category"])
    out = {}
    for code, cs in cats.items():
        spec = [c for c in cs if c not in ("電子工業", "其他", "所有證券")]
        out[code] = spec[0] if spec else cs[0]
    return out


def group_of(code, ind):
    cat = ind.get(code)
    if cat is None and code.startswith("00"):
        cat = "ETF"
    return CAT_TO_GROUP.get(cat, "oldEcon") if cat is not None else None


def turnover_view(turn_rows, inst5=None):
    """turn_rows：最近 65 天（由舊到新），每天 {"turnover": {產業: 億}, "turnoverTotal": 億}。"""
    if len(turn_rows) < 65:
        return None
    last5, prev60 = turn_rows[-5:], turn_rows[-65:-5]
    t5 = sum(r["turnoverTotal"] for r in last5); t60 = sum(r["turnoverTotal"] for r in prev60)
    cats = set.intersection(*[set(r["turnover"]) for r in turn_rows[-65:]])
    rows = []
    for c in cats:
        s5 = sum(r["turnover"][c] for r in last5) / t5; s60 = sum(r["turnover"][c] for r in prev60) / t60
        if s60 > 0:
            rows.append({"name": c[:-1] if c.endswith("業") and not c.endswith("工業") and len(c) >= 3 else c, "share5": round(s5 * 100, 2), "share60": round(s60 * 100, 2), "change": round((s5 / s60 - 1) * 100, 1),
                         "inst5": round((inst5 or {}).get(c, 0.0), 1) if inst5 is not None else None})  # 同 5 天外資＋投信淨買賣（億）：成交比重上升不等於有人在買
    if len(rows) < 15:
        return None
    by_change = sorted(rows, key=lambda r: -r["change"])
    return {"from": turn_rows[-5]["date"], "to": turn_rows[-1]["date"], "groups": len(rows),
            "top": sorted(rows, key=lambda r: -r["share5"])[:5], "inflow": by_change[:3], "outflow": by_change[-3:][::-1]}


def inst_by_cat(rows, ind):
    out = defaultdict(float)
    for d in rows:
        for key in ("foreign", "trust"):
            for code, v in d[key].items():
                cat = SYN.get(ind.get(code), ind.get(code))
                if cat:
                    out[cat] += v
    return out


def summarize(day_rows, ind, generated_at, turn_rows=None):
    """day_rows：最近 21 天（第一天只用來當指數起點），由舊到新。"""
    base, win = day_rows[0], day_rows[1:]
    w5 = win[-5:]; base5 = win[-6] if len(win) >= 6 else None

    def flows(rows, key):
        g = defaultdict(float); per = defaultdict(float); tot = 0.0; unk = 0.0
        for d in rows:
            for code, v in d[key].items():
                grp = group_of(code, ind)
                per[code] += v; tot += v
                if grp is None:
                    unk += v
                else:
                    g[grp] += v
        return g, per, tot, unk

    def rel(name, a, b):
        ia, ib = a["indices"], b["indices"]
        if name in ia and name in ib and TAIEX in ia and TAIEX in ib:
            return (ib[name] / ia[name] - ib[TAIEX] / ia[TAIEX]) * 100
        return None

    f20, fper, ftot, funk = flows(win, "foreign"); t20, tper, ttot, tunk = flows(win, "trust")
    f5, _, ftot5, _ = flows(w5, "foreign"); t5, _, ttot5, _ = flows(w5, "trust")
    names = {}
    for d in win:
        names.update(d["names"])
    groups = []
    for gid, name, kind, _, index in GROUPS:
        row = {"id": gid, "name": name, "kind": kind, "foreign20": round(f20.get(gid, 0.0), 1), "trust20": round(t20.get(gid, 0.0), 1),
               "foreign5": round(f5.get(gid, 0.0), 1), "trust5": round(t5.get(gid, 0.0), 1),
               "rel20": None if not index else rel(index, base, win[-1]), "rel5": None if not index or not base5 else rel(index, base5, win[-1])}
        if gid == "semi":
            row["tsmc"] = {"foreign20": round(fper.get("2330", 0.0), 1), "trust20": round(tper.get("2330", 0.0), 1)}
        groups.append(row)

    def ad(a, b):
        e = [rel(g[4], a, b) for g in GROUPS if g[2] == "electronics"]; c = [rel(g[4], a, b) for g in GROUPS if g[2] == "cash"]
        if any(x is None for x in e + c):
            return None
        return sum(e) / len(e) - sum(c) / len(c)

    stocks = lambda per, rev: [{"code": c, "name": names.get(c, c), "value": round(v, 1)} for c, v in sorted(per.items(), key=lambda kv: kv[1], reverse=rev)
                               if len(c) == 4 and c[0] in "123456789"][:5]
    elec_f = sum(f20.get(g[0], 0.0) for g in GROUPS if g[2] == "electronics")
    return {
        "version": "fund-flow-v1", "generatedAt": generated_at, "asOf": win[-1]["date"],
        "window": {"days": len(win), "from": win[0]["date"], "to": win[-1]["date"]},
        "totals": {"foreign20": round(ftot, 1), "trust20": round(ttot, 1), "foreign5": round(ftot5, 1), "trust5": round(ttot5, 1),
                   "foreignElectronicsShare": round(elec_f / ftot, 3) if ftot < 0 and elec_f < 0 else None,
                   "foreignTsmcShare": round(fper.get("2330", 0.0) / ftot, 3) if ftot < 0 and fper.get("2330", 0.0) < 0 else None,
                   "unclassifiedForeign": round(funk, 1)},
        "groups": groups,
        "attackDefense": {"tw20": ad(base, win[-1]), "tw5": ad(base5, win[-1]) if base5 else None,
                          "highDividend20": rel(HIGH_DIV, base, win[-1]), "highDividend5": rel(HIGH_DIV, base5, win[-1]) if base5 else None},
        "top": {"foreignBuy": stocks(fper, True), "foreignSell": stocks(fper, False), "trustBuy": stocks(tper, True), "trustSell": stocks(tper, False)},
        "turnover": turnover_view(turn_rows or [], inst_by_cat(w5, ind)),
        "stats": {"round62": {"corr2016": 0.54, "corr2007": 0.26, "heavySellTw2016": -2.7, "heavySellTw2007": -2.4, "otherwiseTw2016": 2.3, "otherwiseTw2007": 0.2},
                  "round63": {"heavyHit": [0.55, 0.46], "normalHit": [0.65, 0.67], "decision": "not_supported"},
                  "round64": {"inflowHit5": [0.495, 0.484], "inflowMean5": [0.06, 0.08], "decision": "not_supported"},
                  "round65": {"outflowWeak10": [0.595, 0.626], "outflowMean10": [-0.29, -0.32], "decision": "supported_in_sample"}},
        "errors": [],
    }


def main(out):
    out = Path(out); (out / "days").mkdir(parents=True, exist_ok=True)
    now = dt.datetime.now(TZ); today = now.date()
    errors = []
    ind = industry_map()
    days = trading_days(today)
    need_turn = days[-66:]; need_flow = set(days[-22:])  # 多抓一天：當天資料還沒出時，仍湊得到天數
    rows = []
    for d in need_turn:
        p = out / "days" / f"{d:%Y%m%d}.json"
        r = json.loads(p.read_text()) if p.exists() else {"date": d.isoformat()}
        changed = False
        try:
            if d in need_flow and "foreign" not in r:
                full = build_day(d)
                if full:
                    r.update(full); changed = True
            if "turnover" not in r:
                turn, total = build_turnover(d, ind)
                if turn:
                    r["turnover"], r["turnoverTotal"] = turn, total; changed = True
        except Exception as e:
            errors.append(f"{d}: {str(e)[:80]}")
        if changed:
            p.write_text(json.dumps(r, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        if len(r) > 1:
            rows.append(r)
        elif d != today:
            errors.append(f"{d}: 證交所資料不完整")
    rows.sort(key=lambda r: r["date"])
    flow_rows = [r for r in rows if "foreign" in r][-21:]
    turn_rows = [r for r in rows if "turnover" in r and (not flow_rows or r["date"] <= flow_rows[-1]["date"])]  # 和法人資料對齊同一天
    keep = {f"{d:%Y%m%d}.json" for d in days[-70:]}
    for p in (out / "days").glob("*.json"):
        if p.name not in keep:
            p.unlink()
    if len(flow_rows) < 6:
        raise SystemExit(f"資料不足：{len(flow_rows)} 天；{errors}")
    result = summarize(flow_rows, ind, now.isoformat(timespec="seconds"), turn_rows)
    result["errors"] = errors
    (out / "latest.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    # 每天記錄訊號（第 65 輪：之後用新資料檢查）
    tv = result.get("turnover")
    if tv:
        log = out / "signal-log.csv"
        old = log.read_text().splitlines() if log.exists() else ["date,inflow,outflow"]
        if not any(line.startswith(tv["to"] + ",") for line in old):
            old.append(f'{tv["to"]},{"|".join(r["name"] for r in tv["inflow"])},{"|".join(r["name"] for r in tv["outflow"])}')
            log.write_text("\n".join(old) + "\n", encoding="utf-8")
    print(json.dumps({k: result[k] for k in ("asOf", "window", "totals", "attackDefense", "turnover")}, ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv[1])
