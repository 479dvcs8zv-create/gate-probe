#!/usr/bin/env python3
"""第 74 輪：台積電跌破 200 日線、外資大賣台積電之後的表現（驗證阮慕驊、永豐金的說法）。
擁有者 2026-12-13 20:44「好」（同意 Claude 提的第 74 輪）。題目來自擁有者看的兩支影片與 Gemini 12/13 20:38 的出處查核。
規則在看結果前寫定（REGISTERED_AT），推上 GitHub 後才跑。

用法：python3 -I tools/round74_tsmc_ma200_foreign_backtest.py <股價資料夾> <t86資料夾> <twse-cache資料夾> <輸出資料夾>

共同做法
- 台積電價格用還原報酬接成的指數（除權息不會造成假跌破；同第 69 輪的 load）。
- 大盤用證交所加權股價指數收盤（MI_5MINS_HIST，不含股利；只用在「比大盤多多少」）。
- 訊號當天收盤後才知道，下一個交易日收盤進場；之後 N 天報酬＝進場日收盤到第 N 個交易日收盤。
- 「平常」＝同一段期間每一個交易日當進場日的同樣統計（同樣是下一日收盤進場）。
- 期間切兩段：股價 2006-01～2015-12、2016-01～最新；外資 2012-05～2018-12、2019-01～最新（t86 只到 2026-10-22）。
  事件的「之後 N 天」可以跨到下一段，但事件歸在發生的那一段；最後 N 天不夠的事件不算。

A 台積電跌破 200 日線（阮慕驊：2002 以來 16 次，一年後 11 次上漲，中位數 +28%）
- 200 日線＝最近 200 個交易日還原價的平均（含當天）。
- 事件（主要定義）：當天收盤 < 200 日線，而且前 60 個交易日每天都 ≥ 200 日線（站上很久之後第一次跌破）。
- 另列（不用來下結論）：前 20 個交易日都在上方就算（比較寬，次數多）。
- 每次事件列：日期、之後 60／120／250 天報酬、之後 120 天內最大跌幅（從進場日收盤算）。
- A1 和阮慕驊比：主要定義的事件數、250 天後上漲次數、250 天報酬中位數。
- A2 比平常好還是差：兩段各算事件的 250 天報酬中位數、上漲比例，和「平常」比。
- A3 照著做：收盤跌破 200 日線（隔天收盤）賣出拿現金，站回（隔天收盤）買回；每次換扣 0.2%。
  兩段的年化報酬、最大跌幅，和一直持有比。

B 外資大賣台積電（永豐金：2021-11～2026-11 賣超最多 10% 的日子，之後 20 日 +3.67%、勝率 70%，比大盤 −0.17 個百分點）
- 外資賣超金額＝外資買賣超股數 × 當天收盤（同永豐金的估法）。
- 大賣日（不看未來）：當天賣超金額低於「前 250 個交易日」賣超金額的第 10 百分位（即比過去一年 90% 的日子賣得更多；要賣超、金額 < 0）。
- 每個大賣日列之後 20／60／120 天報酬、比大盤多多少（台積電報酬 − 加權指數報酬），和「平常」比。
- 也照永豐金的方法重算一次（2021-11-01～2026-10-22，用全期排名前 10%；這個方法偷看了全期，只拿來對數字）。

C 兩個一起看（「下方」組和「上方」組互相比，門檻同 B）
- 大賣日分成「台積電在 200 日線下方」和「在上方」兩組，各算之後 60 天報酬、比大盤多多少、上漲比例。

判斷（事先寫定）
- 「值得用」＝兩段都同方向，而且事件的平均和中位數都和平常相差 3 個百分點以上（B、C 看 60 天比大盤；A 看 250 天、門檻 5 個百分點）。
  比平常好 → 可當「之後偏強」的參考；比平常差 → 可當「之後偏弱」的參考；不同方向或差不到門檻 → 不值得用。
- 事件少於 5 次的那一段不下結論，只列數字。
- A3「值得用」＝兩段都「最大跌幅 ≤ 一直持有的 2/3」而且「年化不比一直持有少超過 1 個百分點」（同第 69 輪）。
- 結果只寫進 gate-probe；網站要擁有者看過、同意後才改。
"""
import datetime as dt
import gzip
import csv
import json
import statistics
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from stock_signal_backtest import load  # noqa: E402

REGISTERED_AT = "2026-12-13 20:47 台北"
D = dt.date
COST = 0.002
CODE = "2330"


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


def load_foreign(folder, code):
    out = {}
    for p in sorted(Path(folder).glob("t86-[0-9][0-9][0-9][0-9].csv.gz")):
        with gzip.open(p, "rt", newline="") as f:
            for r in csv.DictReader(f):
                if r["code"] == code:
                    out[D.fromisoformat(r["date"])] = float(r["foreign"])
    return out


def fwd(arr, i, n):
    """i 天收盤訊號 → i+1 收盤進場，持有 n 天。"""
    a, b = i + 1, i + 1 + n
    if b >= len(arr):
        return None
    return arr[b] / arr[a] - 1


def max_dd(arr, i, n):
    a, b = i + 1, i + 1 + n
    if b >= len(arr):
        return None
    seg = arr[a:b + 1]
    return float(np.min(seg / seg[0]) - 1)


def summ(vals):
    v = [x for x in vals if x is not None]
    if not v:
        return {"n": 0}
    return {"n": len(v), "mean": round(100 * statistics.mean(v), 2), "median": round(100 * statistics.median(v), 2),
            "up": round(100 * sum(x > 0 for x in v) / len(v), 1)}


def perf(ret, pos, dates, lo, hi):
    m = np.array([lo <= d <= hi for d in dates]) & ~np.isnan(pos)
    r_s = np.where(m, ret * pos, 0.0)
    sw = np.abs(np.diff(np.r_[pos[0] if not np.isnan(pos[0]) else 0, np.nan_to_num(pos)]))
    r_s = r_s - np.where(m, sw * COST, 0.0)
    r_b = np.where(m, ret, 0.0)
    out = {}
    for name, r in (("照著做", r_s), ("一直持有", r_b)):
        rr = r[m]
        eq = np.cumprod(1 + rr)
        yrs = len(rr) / 245
        out[name] = {"年化%": round(100 * (eq[-1] ** (1 / yrs) - 1), 1),
                     "最大跌幅%": round(100 * float(np.min(eq / np.maximum.accumulate(eq)) - 1), 1)}
    out["每年換幾次"] = round(float(np.sum(sw[m])) / (int(m.sum()) / 245), 1)
    return out


def main(price_folder, t86_folder, cache_folder, out_folder):
    series, _ = load(price_folder)
    rows = series[("twse", CODE)]
    dates = [r[0] for r in rows]
    ret = np.array([0.0 if r[2] is None else r[2] for r in rows]); ret[0] = 0.0
    adj = 100 * np.cumprod(1 + ret)
    close = np.array([r[1] for r in rows])
    T = len(adj)
    cs = np.r_[0.0, np.cumsum(adj)]
    ma = np.full(T, np.nan)
    for i in range(199, T):
        ma[i] = (cs[i + 1] - cs[i - 199]) / 200
    below = adj < ma

    taiex = load_taiex(cache_folder)
    tx = np.array([taiex.get(d, np.nan) for d in dates])
    for i in range(1, T):  # 極少數缺值用前一天
        if np.isnan(tx[i]):
            tx[i] = tx[i - 1]

    P1, P2 = (D(2006, 1, 1), D(2015, 12, 31)), (D(2016, 1, 1), dates[-1])
    res = {"registered_at": REGISTERED_AT, "price_last_date": str(dates[-1])}

    # ---- A
    def events(lookback):
        ev = []
        for i in range(199 + lookback, T):
            if below[i] and not np.isnan(ma[i]) and all((not below[j]) and not np.isnan(ma[j]) for j in range(i - lookback, i)):
                ev.append(i)
        return ev
    A = {}
    for label, lb in (("主要（前60天都在上方）", 60), ("另列（前20天都在上方）", 20)):
        ev = events(lb)
        A[label] = {"事件": [{"日期": str(dates[i]), "60天%": None if fwd(adj, i, 60) is None else round(100 * fwd(adj, i, 60), 1),
                               "120天%": None if fwd(adj, i, 120) is None else round(100 * fwd(adj, i, 120), 1),
                               "250天%": None if fwd(adj, i, 250) is None else round(100 * fwd(adj, i, 250), 1),
                               "120天內最大跌幅%": None if max_dd(adj, i, 120) is None else round(100 * max_dd(adj, i, 120), 1)} for i in ev]}
        for pname, (lo, hi) in (("2006-2015", P1), ("2016-", P2)):
            idx = [i for i in ev if lo <= dates[i] <= hi]
            base = [i for i in range(199, T) if lo <= dates[i] <= hi]
            A[label][pname] = {"事件": {k: summ([fwd(adj, i, k) for i in idx]) for k in (60, 120, 250)},
                               "平常": {k: summ([fwd(adj, i, k) for i in base]) for k in (60, 120, 250)}}
    res["A_跌破200日線"] = A
    # A3
    st = np.where(np.isnan(ma), np.nan, (~below).astype(float))
    pos = np.full(T, np.nan)
    for i in range(T - 2):
        if not np.isnan(st[i]):
            pos[i + 2] = st[i]
    last = np.nan
    for i in range(T):
        if np.isnan(pos[i]):
            pos[i] = last
        else:
            last = pos[i]
    res["A3_照著做"] = {"2006-2015": perf(ret, pos, dates, *P1), "2016-": perf(ret, pos, dates, *P2)}

    # ---- B
    foreign = load_foreign(t86_folder, CODE)
    amt = np.array([foreign[d] * close[i] if d in foreign else np.nan for i, d in enumerate(dates)])
    heavy = np.zeros(T, bool)
    for i in range(T):
        if np.isnan(amt[i]) or amt[i] >= 0:
            continue
        past = amt[max(0, i - 250):i]; past = past[~np.isnan(past)]
        if len(past) >= 200 and amt[i] < np.percentile(past, 10):
            heavy[i] = True
    Q1, Q2 = (D(2012, 5, 1), D(2018, 12, 31)), (D(2019, 1, 1), max(foreign))
    B = {}
    for pname, (lo, hi) in (("2012-2018", Q1), ("2019-", Q2)):
        idx = [i for i in range(T) if heavy[i] and lo <= dates[i] <= hi]
        base = [i for i in range(T) if not np.isnan(amt[i]) and lo <= dates[i] <= hi]
        B[pname] = {}
        for k in (20, 60, 120):
            ex = lambda i: None if fwd(adj, i, k) is None or fwd(tx, i, k) is None else fwd(adj, i, k) - fwd(tx, i, k)  # noqa: E731
            B[pname][f"{k}天"] = {"大賣日": summ([fwd(adj, i, k) for i in idx]), "大賣日比大盤": summ([ex(i) for i in idx]),
                                 "平常": summ([fwd(adj, i, k) for i in base]), "平常比大盤": summ([ex(i) for i in base])}
    # 永豐金方法重算（全期排名，只對數字）
    lo, hi = D(2021, 11, 1), D(2026, 11, 9)
    win = [i for i in range(T) if lo <= dates[i] <= hi and not np.isnan(amt[i])]
    cut = np.percentile(amt[win], 10)
    top = [i for i in win if amt[i] <= cut]
    ex20 = lambda i: None if fwd(adj, i, 20) is None or fwd(tx, i, 20) is None else fwd(adj, i, 20) - fwd(tx, i, 20)  # noqa: E731
    B["永豐金方法重算"] = {"樣本天數": len(win), "最後一天": str(dates[win[-1]]), "前10%天數": len(top),
                     "20天": summ([fwd(adj, i, 20) for i in top]), "20天比大盤": summ([ex20(i) for i in top]),
                     "平常20天": summ([fwd(adj, i, 20) for i in win]), "平常20天比大盤": summ([ex20(i) for i in win])}
    res["B_外資大賣"] = B

    # ---- C
    C = {}
    for pname, (lo, hi) in (("2012-2018", Q1), ("2019-", Q2)):
        C[pname] = {}
        for g, cond in (("200日線下方", True), ("200日線上方", False)):
            idx = [i for i in range(T) if heavy[i] and lo <= dates[i] <= hi and not np.isnan(ma[i]) and bool(below[i]) == cond]
            ex = lambda i: None if fwd(adj, i, 60) is None or fwd(tx, i, 60) is None else fwd(adj, i, 60) - fwd(tx, i, 60)  # noqa: E731
            C[pname][g] = {"60天": summ([fwd(adj, i, 60) for i in idx]), "60天比大盤": summ([ex(i) for i in idx])}
    res["C_兩個一起看"] = C

    out = Path(out_folder); out.mkdir(parents=True, exist_ok=True)
    (out / "summary.json").write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str))
    print(json.dumps(res, ensure_ascii=False, indent=1, default=str))


if __name__ == "__main__":
    main(*sys.argv[1:5])
