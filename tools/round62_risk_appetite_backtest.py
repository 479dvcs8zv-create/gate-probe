#!/usr/bin/env python3
"""第 62 輪：美股「攻守」（高風險板塊 vs 防守板塊）能不能看出台股資金偏積極還是偏保守（電子 vs 現金流族群）？
擁有者 2026-12-02 18:14「美股板塊移動能判斷 現在資金趨於保守喜歡現金流的標的還是喜歡高風險的商品」，
「外資賣超台股其實有些資金也有留下來轉向保守的標的」。第 61 輪是一個板塊對一個族群（不成立）；這輪問的是整體風險偏好。
規則在看結果前寫定（REGISTERED_AT）。

用法：python3 -I tools/round62_risk_appetite_backtest.py <美股資料夾> <台股類股指數資料夾> <外資資料夾> <輸出資料夾>

一、定義（事先寫定）
- 美股攻守＝攻擊型板塊平均報酬 − 防守型板塊平均報酬（同第 58 輪 C1、網站 v268 那一行）：
  攻擊型 XLK、XLY、XLC、XLI、XLF、XLE、XLB；防守型 XLP、XLU、XLV、XLRE（有資料的才算，還原收盤）。
- 台股攻守＝高風險族群平均報酬 − 現金流族群平均報酬（證交所類股指數，價格指數）：
  高風險（電子）：半導體、電腦及週邊、電子零組件、光電、其他電子；
  現金流（保守）：金融保險、食品、通信網路（電信）、油電燃氣。
  電子細分指數 2007-07 才有 → 第一段是 2007-07～2015。
- 對齊同第 61 輪：台股日 t 對「日期比 t 早的最近一個美股交易日」u(t)。
- 限制：台股類股指數不含股利，現金流族群殖利率較高，台股攻守長期會略偏向電子（只影響平均，不影響同步與否）。

二、問題 1「同步」：美股偏攻擊的時候，台股是不是也偏電子？
- 1a 每天：前一晚美股攻守 vs 台股當天攻守，相關係數。兩段都 ≥ 0.15 → 支持。
- 1b 每 20 個台股交易日（不重疊）：同一段 20 天裡，美股攻守和台股攻守正負號相同的比例。兩段都 ≥ 60% → 支持。

三、問題 2「預告」：美股過去 20 天偏攻擊 → 台股之後 20 天偏電子？
- 每 20 個台股交易日：u(t) 為止 20 個美股交易日的攻守 > 0 或 < 0；台股日 t 收盤到 t+20 收盤的攻守。
- 兩段都「美股偏攻擊時台股之後攻守平均 − 美股偏防守時 > 0，而且正負號相同的比例 ≥ 55%」→ 支持。

四、只列數字：外資
- 同一段 20 天裡，外資現貨累計買賣超（億元）和台股攻守的相關；外資賣超最多的 1/4 那些段，台股攻守平均是多少。
- 美股只看科技（XLK − SPY）代替攻守，問題 1、2 的數字。

五、網站怎麼用（事先寫定）
- 問題 1（1a 或 1b）支持 → 板塊區在「美股攻守」旁邊並排「台股攻守」（同期，描述現在資金偏哪邊）。
  都不支持 → 只顯示台股攻守自己的數字，不和美股並排。
- 問題 2 支持 → 加一行「美股偏攻擊／防守時，台股之後 20 天」的歷史數字；不支持 → 註明不能預告。
- 結果只寫進 gate-probe；網站要擁有者看過、同意後才改。
"""
import datetime as dt
import json
import statistics
import sys
from bisect import bisect_left
from collections import defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from round61_us_sector_tw_group_backtest import load_tw, load_us  # noqa: E402

REGISTERED_AT = "2026-12-02 18:16 台北"
D = dt.date
US_ATT, US_DEF = ["XLK", "XLY", "XLC", "XLI", "XLF", "XLE", "XLB"], ["XLP", "XLU", "XLV", "XLRE"]
TW_RISK = ["Semiconductor", "ComputerPeripheralEquipment", "ElectronicPartsComponents", "Optoelectronic", "OtherElectronic"]
TW_CASH = ["FinancialInsurance", "Food", "CommunicationsInternet", "OilGasElectricity"]
PERIODS = (("2007-2015", D(2007, 7, 3), D(2016, 1, 1)), ("2016-", D(2016, 1, 1), D(2100, 1, 1)))


def load_foreign(folder):
    p = Path(folder); out = defaultdict(float)
    for line in (p / "index.jsonl").read_text().splitlines():
        m = json.loads(line); b = p / f"{m['n']}.body"
        if m.get("http_status") != "200" or not b.exists() or "TaiwanStockTotalInstitutionalInvestors" not in m["url"]:
            continue
        for r in json.loads(b.read_text()).get("data") or []:
            if r.get("name") in ("Foreign_Investor", "Foreign_Dealer_Self"):
                out[D.fromisoformat(r["date"])] += float(r["buy"]) - float(r["sell"])
    return dict(out)


def main(us_folder, tw_folder, fi_folder, out):
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    us = load_us(us_folder); tw = load_tw(tw_folder); fi = load_foreign(fi_folder)
    us_days = sorted(us["SPY"]); tw_days = [d for d in sorted(tw["TAIEX"]) if d >= D(2007, 7, 2)]
    u_of = {t: us_days[k] for t in tw_days if (k := bisect_left(us_days, t) - 1) >= 0}

    def r(series, a, b):
        return series[b] / series[a] - 1 if a in series and b in series else None

    def spread(src, att, dfn, a, b):
        x = [v for s in att if (v := r(src.get(s, {}), a, b)) is not None]
        y = [v for s in dfn if (v := r(src.get(s, {}), a, b)) is not None]
        return statistics.fmean(x) - statistics.fmean(y) if len(x) >= max(1, len(att) - 2) and len(y) >= max(1, len(dfn) - 1) else None

    us_ad = lambda a, b: spread(us, US_ATT, US_DEF, a, b)
    us_tech = lambda a, b: (r(us["XLK"], a, b) - r(us["SPY"], a, b)) if r(us["XLK"], a, b) is not None and r(us["SPY"], a, b) is not None else None
    tw_ad = lambda a, b: spread(tw, TW_RISK, TW_CASH, a, b)

    def corr(x, y):
        return float(np.corrcoef(np.array(x), np.array(y))[0, 1]) if len(x) >= 100 else None

    summary = {"registeredAt": REGISTERED_AT, "q1a": {}, "q1b": {}, "q2": {}, "foreign": {}, "tech_only": {}, "latest": {}}
    # 1a 每天
    daily = []
    for i in range(1, len(tw_days)):
        t0, t = tw_days[i - 1], tw_days[i]
        if t not in u_of or t0 not in u_of or u_of[t] == u_of[t0]:
            continue
        a, b, c = us_ad(u_of[t0], u_of[t]), tw_ad(t0, t), us_tech(u_of[t0], u_of[t])
        if a is not None and b is not None:
            daily.append((t, a, b, c))
    for pname, lo, hi in PERIODS:
        rows = [x for x in daily if lo <= x[0] < hi]
        summary["q1a"][pname] = {"corr": corr([x[1] for x in rows], [x[2] for x in rows]), "days": len(rows)}
        rr = [x for x in rows if x[3] is not None]
        summary["tech_only"].setdefault(pname, {})["q1a_corr"] = corr([x[3] for x in rr], [x[2] for x in rr])

    # 每 20 天一段（不重疊）
    def us_back(t, n, fn):
        k = bisect_left(us_days, u_of[t])
        return fn(us_days[k - n], u_of[t]) if t in u_of and k >= n else None

    blocks = []
    for i in range(20, len(tw_days) - 20, 20):
        t = tw_days[i]
        if t not in u_of:
            continue
        same_tw = tw_ad(tw_days[i - 20], t)
        k = bisect_left(us_days, u_of[t]); k0 = bisect_left(us_days, u_of[tw_days[i - 20]])
        same_us = us_ad(us_days[k0], us_days[k]) if k > k0 else None  # 同一段：u(t−20)→u(t)
        past_us = us_back(t, 20, us_ad); past_tech = us_back(t, 20, us_tech)
        fwd_tw = tw_ad(t, tw_days[i + 20])
        fsum = sum(fi.get(d, 0.0) for d in tw_days[i - 19:i + 1]) / 1e8 if all(d in fi for d in tw_days[i - 19:i + 1]) else None
        blocks.append({"t": t, "same_us": same_us, "same_tw": same_tw, "past_us": past_us, "past_tech": past_tech, "fwd_tw": fwd_tw, "foreign": fsum})

    q1_ok, q2_ok = {"a": [], "b": []}, []
    for pname, lo, hi in PERIODS:
        bs = [b for b in blocks if lo <= b["t"] < hi]
        s1 = [b for b in bs if b["same_us"] is not None and b["same_tw"] is not None]
        agree = sum(1 for b in s1 if (b["same_us"] > 0) == (b["same_tw"] > 0)) / len(s1) if s1 else None
        summary["q1b"][pname] = {"n": len(s1), "agree": agree, "corr": corr([b["same_us"] for b in s1], [b["same_tw"] for b in s1]) if len(s1) >= 30 else None}
        s2 = [b for b in bs if b["past_us"] is not None and b["fwd_tw"] is not None]
        up = [b["fwd_tw"] for b in s2 if b["past_us"] > 0]; dn = [b["fwd_tw"] for b in s2 if b["past_us"] <= 0]
        ag2 = sum(1 for b in s2 if (b["past_us"] > 0) == (b["fwd_tw"] > 0)) / len(s2) if s2 else None
        summary["q2"][pname] = {"n": len(s2), "usAttack": {"n": len(up), "twFwd": statistics.fmean(up) if up else None},
                                "usDefense": {"n": len(dn), "twFwd": statistics.fmean(dn) if dn else None}, "agree": ag2}
        s3 = [b for b in s2 if b["past_tech"] is not None]
        summary["tech_only"][pname]["q2_agree"] = sum(1 for b in s3 if (b["past_tech"] > 0) == (b["fwd_tw"] > 0)) / len(s3) if s3 else None
        sf = [b for b in s1 if b["foreign"] is not None]
        if len(sf) >= 30:
            q = sorted(b["foreign"] for b in sf)[len(sf) // 4]
            sell = [b["same_tw"] for b in sf if b["foreign"] <= q]; rest = [b["same_tw"] for b in sf if b["foreign"] > q]
            summary["foreign"][pname] = {"corr": corr([b["foreign"] for b in sf], [b["same_tw"] for b in sf]), "q25": q,
                                         "twWhenHeavySell": statistics.fmean(sell), "twOtherwise": statistics.fmean(rest), "n": len(sf)}
        q1_ok["a"].append((summary["q1a"][pname]["corr"] or 0) >= 0.15)
        q1_ok["b"].append(agree is not None and agree >= 0.60)
        q2_ok.append(bool(up) and bool(dn) and statistics.fmean(up) - statistics.fmean(dn) > 0 and ag2 >= 0.55)
    dec = lambda v: "supported" if all(v) else "partial" if any(v) else "not_supported"
    summary["decision"] = {"q1a": dec(q1_ok["a"]), "q1b": dec(q1_ok["b"]), "q2": dec(q2_ok)}

    # 最新（同一段 20 天、5 天）
    tl, ul = tw_days[-1], us_days[-1]
    summary["latest"] = {"tw": tl.isoformat(), "us": ul.isoformat(),
                         "us20": us_ad(us_days[-21], ul), "us5": us_ad(us_days[-6], ul), "tw20": tw_ad(tw_days[-21], tl), "tw5": tw_ad(tw_days[-6], tl),
                         "twRisk20": {g: r(tw[g], tw_days[-21], tl) - r(tw["TAIEX"], tw_days[-21], tl) for g in TW_RISK},
                         "twCash20": {g: r(tw[g], tw_days[-21], tl) - r(tw["TAIEX"], tw_days[-21], tl) for g in TW_CASH}}
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print(json.dumps({"decision": summary["decision"], "q1a": summary["q1a"], "q1b": summary["q1b"], "q2": summary["q2"]}, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main(*sys.argv[1:5])
