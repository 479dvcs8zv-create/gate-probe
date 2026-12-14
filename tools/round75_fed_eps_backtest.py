#!/usr/bin/env python3
"""第 75 輪：聯準會升息、標普 500 預估 EPS 下修，之後美股、台股會不會比較差？（影片：美股會不會重演 2022）
擁有者 2026-12-14 20:52「都測」。規則在看結果前寫定（REGISTERED_AT），推上 GitHub 後才跑。

用法：python3 -I tools/round75_fed_eps_backtest.py <fed-eps 資料夾> <twse-cache 資料夾> <輸出資料夾>

資料
- 聯邦基金目標利率（紐約聯準會 EFFR 檔的 target_from/target_to；2008-12-16 以前只有單一目標，用 target_from）。2005-01～2026-12-10。
- 標普 500 收盤（價格指數）；加權指數收盤（證交所，價格指數）。
- FactSet 週報的未來 12 個月本益比（2016-12～2026-12-11）。預估 EPS＝報告日前一個美股交易日收盤 ÷ 本益比。
- 報酬一律用價格指數（不含股利），「之後 N 天」＝訊號後第一個交易日收盤進場，持有 N 個交易日（各市場自己的交易日）。
  美國的訊號日 t：台股從「日期 > t 的第一個台股交易日」收盤進場（台北時間晚一天才知道）。

一 升息期（2005～2026，兩段：2005-2015、2016-最新）
- 目標利率上限「變動日」：和前一天不同的那天。
- 每天的狀態：最近 250 個美股交易日內有變動，而且最近一次是調升 → 升息期；最近一次是調降 → 降息期；250 天內沒變動 → 不動期。
- 每個交易日依狀態分組，算之後 60 天美股、台股報酬（平均、中位數、上漲比例），和「其他日子」比。
- 另列「一個升息循環的第一次升息」（之前 250 天沒有升息）：日期與之後 60／120／250 天美股、台股報酬（只列，不下結論）。

二 預估 EPS 下修（2017～2026，兩段：2017-01～2021-12、2022-01～最新）
- 下修週：預估 EPS 比 13 週前（同一系列往前第 13 份報告，日期差 80～100 天才算）低 1% 以上。
- 另列：比 4 週前低 1% 以上（不下結論）。
- 每份報告當一個訊號日，算之後 60 天美股、台股報酬，下修週 vs 其他週。

三 兩個一起：下修週裡，同時是升息期的 vs 不是升息期的（只列，樣本很少）。

判斷（事先寫定，同第 74 輪）
- 「值得用」＝兩段都同方向，而且平均和中位數都和「其他日子」相差 3 個百分點以上（60 天）。
- 某一段少於 5 個獨立事件（升息期以「段」數算：連續同狀態算一段；下修以「連續下修週」算一段）→ 那段不下結論。
- 每日（每週）訊號的 60 天報酬互相重疊，平均數的可信度比看起來低；只當描述，不做統計檢定。
- 結果只寫進 gate-probe；網站要擁有者看過、同意後才改。
"""
import bisect
import csv
import datetime as dt
import json
import statistics
import sys
from pathlib import Path

REGISTERED_AT = "2026-12-14 20:53 台北"
D = dt.date


def read_csv(p):
    return list(csv.DictReader(open(p)))


def load_taiex(folder):
    out = {}
    for p in sorted(Path(folder).glob("MI_5MINS_HIST_*.json")):
        j = json.loads(p.read_text())
        if j.get("stat") != "OK":
            continue
        for r in j.get("data") or []:
            y, m, d = r[0].strip().split("/")
            out[D(int(y) + 1911, int(m), int(d))] = float(r[4].replace(",", ""))
    return out


class Mkt:
    def __init__(self, series):
        self.d = sorted(series)
        self.c = [series[x] for x in self.d]

    def fwd_after(self, t, n):
        """日期 > t 的第一個交易日收盤進場，持有 n 天。"""
        a = bisect.bisect_right(self.d, t)
        b = a + n
        if b >= len(self.d):
            return None
        return self.c[b] / self.c[a] - 1


def summ(v):
    v = [x for x in v if x is not None]
    if not v:
        return {"n": 0}
    return {"n": len(v), "mean": round(100 * statistics.mean(v), 2), "median": round(100 * statistics.median(v), 2),
            "up": round(100 * sum(x > 0 for x in v) / len(v), 1)}


def episodes(flags):
    n, prev = 0, False
    for f in flags:
        if f and not prev:
            n += 1
        prev = f
    return n


def main(fe, cache, outdir):
    fe = Path(fe)
    spx = Mkt({D.fromisoformat(r["date"]): float(r["close"]) for r in read_csv(fe / "spx.csv")})
    twx = Mkt(load_taiex(cache))
    res = {"registered_at": REGISTERED_AT}

    # ---- 一 升息期
    eff = read_csv(fe / "effr.csv")
    days, tgt = [], []
    for r in eff:
        t = r["target_to"] or r["target_from"]
        if not t:
            continue
        days.append(D.fromisoformat(r["date"])); tgt.append(float(t))
    changes = [(i, 1 if tgt[i] > tgt[i - 1] else -1) for i in range(1, len(tgt)) if tgt[i] != tgt[i - 1]]
    state = []
    ci = 0
    last = None
    for i in range(len(days)):
        while ci < len(changes) and changes[ci][0] <= i:
            last = changes[ci]; ci += 1
        if last is None or i - last[0] > 250:
            state.append("不動")
        else:
            state.append("升息" if last[1] > 0 else "降息")
    res["目標利率變動"] = [{"日期": str(days[i]), "方向": "升" if s > 0 else "降", "調整後上限": tgt[i]} for i, s in changes]
    one = {}
    for pname, (lo, hi) in (("2005-2015", (D(2005, 1, 1), D(2015, 12, 31))), ("2016-", (D(2016, 1, 1), days[-1]))):
        idx = [i for i in range(len(days)) if lo <= days[i] <= hi]
        one[pname] = {}
        for st in ("升息", "降息", "不動"):
            a = [i for i in idx if state[i] == st]
            b = [i for i in idx if state[i] != st]
            one[pname][st] = {"段數": episodes([state[i] == st for i in idx]), "天數": len(a)}
            for mname, m in (("美股", spx), ("台股", twx)):
                one[pname][st][mname] = {"這段期間": summ([m.fwd_after(days[i], 60) for i in a]),
                                         "其他日子": summ([m.fwd_after(days[i], 60) for i in b])}
    res["一_升息期_60天"] = one
    first = []
    last_hike = None
    for i, s in changes:
        if s > 0:
            if last_hike is None or i - last_hike > 250:
                first.append(i)
            last_hike = i
    res["一_第一次升息"] = [{"日期": str(days[i]), **{f"{mn}{n}天%": (None if m.fwd_after(days[i], n) is None else round(100 * m.fwd_after(days[i], n), 1))
                                                    for mn, m in (("美股", spx), ("台股", twx)) for n in (60, 120, 250)}} for i in first]

    # ---- 二 EPS 下修
    fs = [r for r in read_csv(fe / "factset_pe.csv") if r["forward_pe"]]
    rep = []
    for r in fs:
        rd = D.fromisoformat(r["report_date"])
        k = bisect.bisect_left(spx.d, rd) - 1  # 報告日前一個美股交易日
        if k < 0:
            continue
        rep.append((rd, spx.c[k] / float(r["forward_pe"])))
    res["預估EPS筆數"] = len(rep)

    def down(i, lag):
        if i - lag < 0:
            return None
        gap = (rep[i][0] - rep[i - lag][0]).days
        lo, hi = (80, 100) if lag == 13 else (25, 35)
        if not lo <= gap <= hi:
            return None
        return rep[i][1] / rep[i - lag][1] - 1 <= -0.01
    two = {}
    for lag in (13, 4):
        lab = "主要（比13週前低1%以上）" if lag == 13 else "另列（比4週前低1%以上）"
        two[lab] = {}
        for pname, (lo, hi) in (("2017-2021", (D(2017, 1, 1), D(2021, 12, 31))), ("2022-", (D(2022, 1, 1), D(2100, 1, 1)))):
            idx = [i for i in range(len(rep)) if lo <= rep[i][0] <= hi and down(i, lag) is not None]
            a = [i for i in idx if down(i, lag)]
            b = [i for i in idx if not down(i, lag)]
            two[lab][pname] = {"下修週": len(a), "連續下修段數": episodes([bool(down(i, lag)) for i in idx]), "其他週": len(b),
                               "下修週日期": [str(rep[i][0]) for i in a]}
            for mname, m in (("美股", spx), ("台股", twx)):
                two[lab][pname][mname] = {"下修週": summ([m.fwd_after(rep[i][0], 60) for i in a]),
                                          "其他週": summ([m.fwd_after(rep[i][0], 60) for i in b])}
    res["二_EPS下修_60天"] = two

    # ---- 三 兩個一起
    st_by_day = dict(zip(days, state))

    def st_at(d0):
        k = bisect.bisect_right(days, d0) - 1
        return state[k] if k >= 0 else None
    idx = [i for i in range(len(rep)) if down(i, 13)]
    three = {}
    for g, cond in (("下修且升息期", True), ("下修但不是升息期", False)):
        a = [i for i in idx if (st_at(rep[i][0]) == "升息") == cond]
        three[g] = {"週數": len(a), "連續段數": episodes([i in a for i in range(len(rep))]), "日期": [str(rep[i][0]) for i in a]}
        for mname, m in (("美股", spx), ("台股", twx)):
            three[g][mname] = summ([m.fwd_after(rep[i][0], 60) for i in a])
    res["三_兩個一起_60天"] = three
    del st_by_day

    out = Path(outdir); out.mkdir(parents=True, exist_ok=True)
    (out / "summary.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main(*sys.argv[1:4])
