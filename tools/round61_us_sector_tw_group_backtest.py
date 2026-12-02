#!/usr/bin/env python3
"""第 61 輪：美股 11 大板塊 → 對應的台股族群（類股指數）。有沒有連動？美股板塊強弱能不能預告台股族群接下來的強弱？
擁有者 2026-12-02 17:59「有辦法重美股11大板塊對應台股的族群嗎？」。規則在看結果前寫定（REGISTERED_AT）。

用法：python3 -I tools/round61_us_sector_tw_group_backtest.py <美股 url-probe 資料夾> <台股類股指數 url-probe 資料夾> <輸出資料夾>

一、資料
- 美股：Yahoo 11 檔板塊 ETF 和 SPY，用還原收盤（含股利）。
- 台股：證交所類股指數（FinMind TaiwanStockPrice，例如 Semiconductor＝半導體類指數），加權指數 TAIEX。都是價格指數（不含股利）。
- 對齊：台股日 t 用「日期比 t 早的最近一個美股交易日」u(t)（美股收盤在台北隔天清晨）。台股 t−1→t 的報酬對美股 u(t−1)→u(t) 的累積報酬；
  u(t)＝u(t−1)（美股休市）那天不算。
- 相對強弱：台股族群＝類股指數報酬 − 加權指數報酬；美股板塊＝ETF 報酬 − SPY 報酬。
- 分 2006–2015、2016–（XLRE 2015-10、XLC 2018-06 才有，之前的那段不算）。

二、對應表（事先寫定，照產業內容對；一個美股板塊可對多個台股類股）
- XLK 資訊科技 → 半導體、電腦及週邊設備、電子零組件
- XLC 通訊服務 → 通信網路
- XLY 非必需消費 → 汽車、貿易百貨、觀光事業、紡織纖維
- XLP 必需消費 → 食品
- XLF 金融 → 金融保險
- XLI 工業 → 電機機械、航運、電器電纜
- XLV 醫療保健 → 生技醫療（2007-07 起才有這個指數）
- XLE 能源 → 油電燃氣
- XLB 原物料 → 塑膠、化學（2007-07 起）、鋼鐵、水泥
- XLU 公用事業 → 油電燃氣（台灣沒有上市電力公司，和能源共用）
- XLRE 房地產 → 建材營造
- 比較組（「沒對到」）：其他 27 個類股指數裡不在這個板塊對應名單的（不含電子類、其他類、化學生技醫療類這三個總類）。

三、問題 1「連動」（同一晚的美股 → 台股隔天）：每天的相關係數
- 每個美股板塊：對到的台股類股（逐一算再平均）相關係數 − 沒對到的類股平均相關係數。
- 某段有 250 天以上才判斷。差 ≥ 0.05 → 那個板塊在那段「有對上」。
- 兩段都有 2/3 以上的板塊「有對上」→ 支持對應表；只有一段 → 部分支持；都沒有 → 不支持。

四、問題 2「預告」（美股強的板塊 → 台股對應族群接下來 20 天）
- 每 20 個台股交易日檢查一次（不重疊）：用 u(t) 為止 20 個美股交易日的相對強弱排 11 個板塊（至少 9 個有資料），
  取前 3 名、後 3 名板塊對到的台股類股（兩邊都有的拿掉），算台股日 t 收盤到 t+20 收盤的相對報酬（類股平均）。
  差＝前 3 名的族群 − 後 3 名的族群。
- 兩段都「平均差 > 0 而且差 > 0 的次數 ≥ 55%」→ 支持；只有一段 → 部分支持；都沒有 → 不支持。
- 只列數字：改從 t−1 收盤算（含當天開盤跳空，實際做不到）；改用 5 天排名、之後 5 天。

五、網站怎麼用（事先寫定）
- 問題 1 支持或部分支持 → 板塊表每一列加「對應台股族群」和它的 5 日／20 日相對加權指數強弱（同期數字並排看）。
  不支持 → 只列對應名稱和這輪量到的相關係數，不並排強弱。
- 問題 2 支持 → 加一行「美股前 3 名板塊對應的台股族群」並附歷史平均差；不支持 → 註明「美股板塊強弱不能預告台股族群之後 20 天」。
- 結果只寫進 gate-probe；網站要擁有者看過、同意後才改。
"""
import datetime as dt
import json
import statistics
import sys
from bisect import bisect_left
from pathlib import Path

import numpy as np

REGISTERED_AT = "2026-12-02 18:02 台北"
D = dt.date
SECTORS = ["XLK", "XLC", "XLY", "XLP", "XLF", "XLI", "XLV", "XLE", "XLB", "XLU", "XLRE"]
US_NAMES = {"XLK": "資訊科技", "XLC": "通訊服務", "XLY": "非必需消費", "XLP": "必需消費", "XLF": "金融", "XLI": "工業", "XLV": "醫療保健",
            "XLE": "能源", "XLB": "原物料", "XLU": "公用事業", "XLRE": "房地產"}
MAP = {"XLK": ["Semiconductor", "ComputerPeripheralEquipment", "ElectronicPartsComponents"], "XLC": ["CommunicationsInternet"],
       "XLY": ["Automobile", "TradingConsumersGoods", "Tourism", "Textiles"], "XLP": ["Food"], "XLF": ["FinancialInsurance"],
       "XLI": ["ElectricMachinery", "ShippingTransportation", "ElectricalCable"], "XLV": ["BiotechnologyMedicalCare"], "XLE": ["OilGasElectricity"],
       "XLB": ["Plastics", "Chemical", "IronSteel", "Cement"], "XLU": ["OilGasElectricity"], "XLRE": ["BuildingMaterialConstruction"]}
POOL = ["Semiconductor", "ComputerPeripheralEquipment", "ElectronicPartsComponents", "Optoelectronic", "OtherElectronic", "ElectronicProductsDistribution",
        "InformationService", "CommunicationsInternet", "Automobile", "TradingConsumersGoods", "Tourism", "Textiles", "Food", "FinancialInsurance",
        "ElectricMachinery", "ShippingTransportation", "ElectricalCable", "BiotechnologyMedicalCare", "Chemical", "OilGasElectricity", "Plastics",
        "IronSteel", "Cement", "GlassCeramic", "PaperPulp", "Rubber", "BuildingMaterialConstruction"]
TW_NAMES = {"Semiconductor": "半導體", "ComputerPeripheralEquipment": "電腦及週邊", "ElectronicPartsComponents": "電子零組件", "Optoelectronic": "光電",
            "OtherElectronic": "其他電子", "ElectronicProductsDistribution": "電子通路", "InformationService": "資訊服務", "CommunicationsInternet": "通信網路",
            "Automobile": "汽車", "TradingConsumersGoods": "貿易百貨", "Tourism": "觀光事業", "Textiles": "紡織纖維", "Food": "食品", "FinancialInsurance": "金融保險",
            "ElectricMachinery": "電機機械", "ShippingTransportation": "航運", "ElectricalCable": "電器電纜", "BiotechnologyMedicalCare": "生技醫療",
            "Chemical": "化學", "OilGasElectricity": "油電燃氣", "Plastics": "塑膠", "IronSteel": "鋼鐵", "Cement": "水泥", "GlassCeramic": "玻璃陶瓷",
            "PaperPulp": "造紙", "Rubber": "橡膠", "BuildingMaterialConstruction": "建材營造"}
PERIODS = (("2006-2015", D(2006, 1, 1), D(2016, 1, 1)), ("2016-", D(2016, 1, 1), D(2100, 1, 1)))


def load_us(folder):
    p = Path(folder); out = {}
    for line in (p / "index.jsonl").read_text().splitlines():
        m = json.loads(line); b = p / f"{m['n']}.body"
        if m.get("http_status") != "200" or not b.exists() or "finance.yahoo.com" not in m["url"]:
            continue
        sym = m["url"].split("/chart/")[1].split("?")[0].replace("%5E", "^")
        res = json.loads(b.read_bytes())["chart"]["result"][0]
        q = res["indicators"]["quote"][0]["close"]; adj = (res["indicators"].get("adjclose") or [{}])[0].get("adjclose") or q
        out[sym] = dict(sorted({dt.datetime.utcfromtimestamp(t).date(): v for t, v in zip(res["timestamp"], adj) if v is not None and v > 0}.items()))
    return out


def load_tw(folder):
    p = Path(folder); out = {}
    for line in (p / "index.jsonl").read_text().splitlines():
        m = json.loads(line); b = p / f"{m['n']}.body"
        if m.get("http_status") != "200" or not b.exists():
            continue
        sid = m["url"].split("data_id=")[1].split("&")[0]
        rows = {}
        for r in json.loads(b.read_bytes()).get("data", []):
            try:
                v = float(r["close"])
                if v > 0:
                    rows[D.fromisoformat(r["date"])] = v
            except (KeyError, TypeError, ValueError):
                pass
        if rows:
            out[sid] = dict(sorted(rows.items()))
    return out


def corr(x, y):
    if len(x) < 250:
        return None
    a, b = np.array(x), np.array(y)
    if a.std() == 0 or b.std() == 0:
        return None
    return float(np.corrcoef(a, b)[0, 1])


def main(us_folder, tw_folder, out):
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    us = load_us(us_folder); tw = load_tw(tw_folder)
    us_days = sorted(us["SPY"]); tw_days = [d for d in sorted(tw["TAIEX"]) if d >= D(2005, 6, 1)]
    # u(t)：日期比 t 早的最近一個美股交易日
    u_of = {}
    for t in tw_days:
        k = bisect_left(us_days, t) - 1
        if k >= 0:
            u_of[t] = us_days[k]

    def us_ret(sym, a, b):
        s = us.get(sym, {})
        return s[b] / s[a] - 1 if a in s and b in s else None

    def tw_ret(sid, a, b):
        s = tw.get(sid, {})
        return s[b] / s[a] - 1 if a in s and b in s else None

    # 每天的資料列：(t, 美股各板塊相對, 台股各類股相對)
    daily = []
    for i in range(1, len(tw_days)):
        t0, t = tw_days[i - 1], tw_days[i]
        if t not in u_of or t0 not in u_of or u_of[t] == u_of[t0]:
            continue
        spy = us_ret("SPY", u_of[t0], u_of[t]); tx = tw_ret("TAIEX", t0, t)
        if spy is None or tx is None:
            continue
        usr = {s: (r - spy) for s in SECTORS if (r := us_ret(s, u_of[t0], u_of[t])) is not None}
        twr = {g: (r - tx) for g in POOL if (r := tw_ret(g, t0, t)) is not None}
        daily.append((t, usr, twr))

    summary = {"registeredAt": REGISTERED_AT, "first": daily[0][0].isoformat(), "last": daily[-1][0].isoformat(), "q1": {}, "q2": {}, "latest": {}, "checks": {}}

    # 問題 1：連動
    q1_pass = {}
    for pname, lo, hi in PERIODS:
        rows = [r for r in daily if lo <= r[0] < hi]; res = {}; passed = []
        for s in SECTORS:
            cs = {}
            for g in POOL:
                pairs = [(u[s], w[g]) for _, u, w in rows if s in u and g in w]
                c = corr([a for a, _ in pairs], [b for _, b in pairs])
                if c is not None:
                    cs[g] = (c, len(pairs))
            matched = [cs[g][0] for g in MAP[s] if g in cs]; other = [cs[g][0] for g in POOL if g in cs and g not in MAP[s]]
            if not matched or not other:
                res[s] = None; continue
            mm, oo = statistics.fmean(matched), statistics.fmean(other)
            best = sorted(cs.items(), key=lambda kv: -kv[1][0])[:3]
            res[s] = {"matched": mm, "others": oo, "diff": mm - oo, "days": max(n for _, n in cs.values()), "pass": mm - oo >= 0.05,
                      "byGroup": {g: cs[g][0] for g in MAP[s] if g in cs}, "top3": [[g, c] for g, (c, _) in best]}
            passed.append(mm - oo >= 0.05)
        summary["q1"][pname] = res
        q1_pass[pname] = (sum(passed), len(passed), bool(passed) and sum(passed) >= len(passed) * 2 / 3)

    # 問題 2：預告
    tw_idx = {d: i for i, d in enumerate(tw_days)}
    def us_rel_n(s, u_end, n):
        k = bisect_left(us_days, u_end)
        if k < n or us_days[k] != u_end:
            return None
        a = us_days[k - n]; r, spy = us_ret(s, a, u_end), us_ret("SPY", a, u_end)
        return None if r is None or spy is None else r - spy

    def run_q2(look, hold, from_prev_close):
        out_rows = []
        start = next(i for i, d in enumerate(tw_days) if d >= D(2006, 1, 1))
        for i in range(start, len(tw_days) - hold, hold):
            t = tw_days[i]
            if t not in u_of:
                continue
            ranks = {s: v for s in SECTORS if (v := us_rel_n(s, u_of[t], look)) is not None}
            if len(ranks) < 9:
                continue
            order = sorted(ranks, key=lambda s: -ranks[s]); top, bot = order[:3], order[-3:]
            tg = {g for s in top for g in MAP[s]}; bg = {g for s in bot for g in MAP[s]}
            tg, bg = tg - bg, bg - tg
            a, b = (tw_days[i - 1] if from_prev_close else t), tw_days[i + hold]
            tx = tw_ret("TAIEX", a, b)
            if tx is None:
                continue
            x = [r - tx for g in tg if (r := tw_ret(g, a, b)) is not None]
            y = [r - tx for g in bg if (r := tw_ret(g, a, b)) is not None]
            if not x or not y:
                continue
            out_rows.append((t, statistics.fmean(x) - statistics.fmean(y)))
        res = {}
        for pname, lo, hi in PERIODS:
            v = [d for t, d in out_rows if lo <= t < hi]
            res[pname] = {"n": len(v), "mean": statistics.fmean(v) if v else None, "hit": sum(1 for d in v if d > 0) / len(v) if v else None}
        return res

    summary["q2"]["main_20_20"] = run_q2(20, 20, False)
    summary["q2"]["prevclose_20_20"] = run_q2(20, 20, True)
    summary["q2"]["main_5_5"] = run_q2(5, 5, False)

    q2ok = [r["n"] >= 30 and r["mean"] > 0 and r["hit"] >= 0.55 for r in summary["q2"]["main_20_20"].values()]
    q1ok = [v[2] for v in q1_pass.values()]
    summary["checks"] = {"q1": {k: list(v) for k, v in q1_pass.items()}, "q2": q2ok}
    summary["decision"] = {"q1": "supported" if all(q1ok) else "partial" if any(q1ok) else "not_supported",
                           "q2": "supported" if all(q2ok) else "partial" if any(q2ok) else "not_supported"}

    # 最新：各板塊 20／5 日相對強弱，和對到的台股類股同期相對強弱
    u_last = us_days[-1]; t_last = tw_days[-1]
    def tw_rel_n(g, n):
        i = tw_idx[t_last]
        if i < n:
            return None
        a = tw_days[i - n]; r, tx = tw_ret(g, a, t_last), tw_ret("TAIEX", a, t_last)
        return None if r is None or tx is None else r - tx
    summary["latest"] = {"us": u_last.isoformat(), "tw": t_last.isoformat(), "rows": [
        {"sector": s, "name": US_NAMES[s], "us5": us_rel_n(s, u_last, 5), "us20": us_rel_n(s, u_last, 20),
         "tw": [{"id": g, "name": TW_NAMES[g], "tw5": tw_rel_n(g, 5), "tw20": tw_rel_n(g, 20)} for g in MAP[s]]} for s in SECTORS]}
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"decision": summary["decision"], "checks": summary["checks"]}, ensure_ascii=False))


if __name__ == "__main__":
    main(*sys.argv[1:4])
