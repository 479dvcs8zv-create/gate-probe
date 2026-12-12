#!/usr/bin/env python3
"""第 63 輪：外資大賣超的那段時間裡「逆勢買進」的股票，之後有沒有比較強？
擁有者 2026-12-02 18:25「外資在賣超的時候也有買所以也有一定關係？」。規則在看結果前寫定（REGISTERED_AT）。

用法：
  python3 -I tools/round63_foreign_buys_during_selloff_backtest.py dates <外資資料夾> <股價資料夾>          → 印出要抓持股的日期
  python3 -I tools/round63_foreign_buys_during_selloff_backtest.py run <外資資料夾> <股價資料夾> <持股資料夾,...> <輸出資料夾>

一、時間段（事先寫定）
- 從 2007 年第一個交易日起，每 20 個上市交易日切一段（不重疊）。段的外資買賣超＝段內每天外資現貨買賣超加總（FinMind，上市）。
- 「外資大賣段」＝這段的加總 ≤ 段開始前 3 年（756 個交易日）所有 20 日加總的第 20 百分位（同第 59 輪 F2）。其他段＝一般段。
- 只用之後 60 個交易日的股價都在手上的段（股價到 2026-10-22）。

二、每檔股票在一段裡外資買了多少（事先寫定）
- 證交所「外資投資持股統計」（MI_QFIIS）段開始前一天和段最後一天的「全體外資持有股數」相減，除以開始那天的發行股數（百分點）。
- 只算 4 碼、第一碼 1～9 的普通股；兩天都有資料、發行股數變動 ≤ 5%（避免增減資讓數字失真）。
- 每段把股票照這個數字分成 5 組：第 5 組＝外資買最多（占股本比例），第 1 組＝賣最多。

三、之後的表現
- 從段最後一天收盤起 20、60 個交易日的還原報酬（含除權息），減掉同段所有股票的平均（等權）。
- 2026-12-12 修正：外資持股統計、外資買賣超都在段最後一天盤後才公布，改成「段最後一天 t 算訊號、t+1 收盤進場」，
  之後 20、60 個交易日從 t+1 收盤起算（同第 64～66 輪）。原本的 t 收盤進場只留作對照：設 SAME_DAY_ENTRY=1 才會用。
- 原本：中間有一天報酬算不出來就不算那檔。2026-12-12 修正（外部審查問題 2，存活者偏差）：改成和 stock_signal_backtest.py 一樣，
  算不出報酬的那天（停牌、無法還原）當 0，中途下市就算到最後一個交易日（含下市前的跌幅），不再整檔剔除。
  原本的剔除寫法只留作對照：設 DROP_MISSING=1 才會用。

四、事先寫定的判斷（看外資大賣段）
- 主要：60 天「第 5 組 − 第 1 組」。2007–2015、2016– 兩段都「平均 > 0 而且 > 0 的段數 ≥ 60%」→ 支持（外資逆勢買的之後比較強）。
  只有一段 → 部分支持；都沒有 → 不支持。至少要 8 個大賣段才判斷。
- 只列數字：20 天的同樣比較；一般段的同樣比較（看大賣段是不是比平常更有參考性）；第 5 組本身比平均強多少。

五、網站怎麼用（事先寫定）
- 支持 → 個股報告可以加一行「外資大賣期間逆勢買進（占股本 x 個百分點）」並附歷史數字；部分支持或不支持 → 只列數字，不加評語。
- 結果只寫進 gate-probe；網站要擁有者看過、同意後才改。
"""
import datetime as dt
import json
import os
import statistics
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from round62_risk_appetite_backtest import load_foreign  # noqa: E402
from stock_signal_backtest import load  # noqa: E402

REGISTERED_AT = "2026-12-02 18:27 台北"
D = dt.date
PERIODS = (("2007-2015", D(2007, 1, 1), D(2016, 1, 1)), ("2016-", D(2016, 1, 1), D(2100, 1, 1)))


def trading_days(price_folder):
    rows = (Path(price_folder) / "twse-days.csv").read_text().splitlines()[1:]
    return [D.fromisoformat(r.split(",")[0]) for r in rows if r.split(",")[-1] == "ok"]


def windows(fi, days):
    """回傳 [(開始前一天, 最後一天, 外資加總, 是否大賣段)]。"""
    k0 = next(i for i, d in enumerate(days) if d >= D(2007, 1, 1)) - 1
    last_ok = len(days) - 61
    sums = {}
    for i in range(20, len(days)):
        seg = days[i - 19:i + 1]
        if all(d in fi for d in seg):
            sums[days[i]] = sum(fi[d] for d in seg)
    out = []
    for i in range(k0, last_ok - 20, 20):
        s, e = days[i], days[i + 20]
        if e not in sums:
            continue
        hist = [v for d, v in sums.items() if days[max(0, i - 756)] <= d <= s]
        if len(hist) < 500:
            continue
        q = sorted(hist)[len(hist) // 5]
        out.append((s, e, sums[e], sums[e] <= q))
    return out


def load_holdings(folders):
    out = {}
    for folder in folders.split(","):
        p = Path(folder)
        for line in (p / "index.jsonl").read_text().splitlines():
            m = json.loads(line); b = p / f"{m['n']}.body"
            if m.get("http_status") != "200" or not b.exists():
                continue
            d = json.loads(b.read_bytes())
            if d.get("stat") != "OK":
                continue
            day = D(int(d["date"][:4]), int(d["date"][4:6]), int(d["date"][6:]))
            rows = {}
            for r in d.get("data") or []:
                code = str(r[0]).strip()
                if len(code) == 4 and code[0] in "123456789":
                    try:
                        rows[code] = (float(str(r[3]).replace(",", "")), float(str(r[5]).replace(",", "")))
                    except ValueError:
                        pass
            out[day] = rows
    return out


def main_dates(fi_folder, price_folder):
    fi = load_foreign(fi_folder); days = trading_days(price_folder)
    ws = windows(fi, days)
    print(" ".join(sorted({d.strftime("%Y%m%d") for s, e, _, _ in ws for d in (s, e)})))


def main_run(fi_folder, price_folder, hold_folders, out):
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    fi = load_foreign(fi_folder); days = trading_days(price_folder); ws = windows(fi, days)
    hold = load_holdings(hold_folders)
    series, _ = load(price_folder)
    px = {code: {r[0]: r[2] for r in rows} for (mkt, code), rows in series.items() if mkt == "twse"}
    idx = {d: i for i, d in enumerate(days)}
    same_day = os.environ.get("SAME_DAY_ENTRY") == "1"
    drop_missing = os.environ.get("DROP_MISSING") == "1"

    def fwd(code, e, h):
        s = px.get(code); i = idx[e]
        if not s or e not in s:
            return None
        v = 1.0
        # 外資持股統計在段最後一天 e 盤後才公布，所以預設 e+1 收盤進場（2026-12-12 起，同第 64～66 輪）。
        # SAME_DAY_ENTRY=1 只用來重現 2026-12-02 原始結果（e 收盤進場）；STRICT_TIMING=1 仍可用，等同預設。
        k = 1 if same_day else 2
        seg = days[i + k:i + k + h]
        if len(seg) < h:
            return None
        for d in seg:
            r = s.get(d)
            if r is None:
                # 2026-12-12 起預設：停牌、無法還原的那天當 0；下市後沒有資料也當 0（＝算到最後一個交易日），不剔除。
                # DROP_MISSING=1 只用來重現原本「中間缺一天就整檔不算」的結果。
                if drop_missing:
                    return None
                continue
            v *= 1 + r
        return v - 1

    rows = []
    for s, e, fsum, heavy in ws:
        if s not in hold or e not in hold:
            continue
        a, b = hold[s], hold[e]; sig = {}
        for code, (issued0, held0) in a.items():
            if code in b and issued0 > 0 and abs(b[code][0] / issued0 - 1) <= 0.05:
                sig[code] = (b[code][1] - held0) / issued0 * 100
        res = {}
        for h in (20, 60):
            f = {c: r for c in sig if (r := fwd(c, e, h)) is not None}
            if len(f) < 100:
                continue
            avg = statistics.fmean(f.values()); order = sorted(f, key=lambda c: sig[c]); n = len(order) // 5
            q1, q5 = order[:n], order[-n:]
            res[h] = {"q5": statistics.fmean(f[c] for c in q5) - avg, "q1": statistics.fmean(f[c] for c in q1) - avg, "n": len(f)}
        if res:
            rows.append({"start": s.isoformat(), "end": e.isoformat(), "foreign_bn": fsum / 1e8, "heavy": heavy, "res": res})

    summary = {"registeredAt": REGISTERED_AT, "entry": "t_close" if same_day else "t+1_close", "missing": "drop" if drop_missing else "keep_to_last_day", "windows": len(rows), "results": {}, "checks": {}}
    ok = []
    for pname, lo, hi in PERIODS:
        for kind in ("heavy", "normal"):
            sel = [r for r in rows if lo <= D.fromisoformat(r["end"]) < hi and r["heavy"] == (kind == "heavy")]
            st = {}
            for h in (20, 60):
                sp = [r["res"][h]["q5"] - r["res"][h]["q1"] for r in sel if h in r["res"]]
                q5 = [r["res"][h]["q5"] for r in sel if h in r["res"]]
                st[h] = {"n": len(sp), "spread": statistics.fmean(sp) if sp else None, "hit": sum(1 for x in sp if x > 0) / len(sp) if sp else None,
                         "q5vsAvg": statistics.fmean(q5) if q5 else None}
            summary["results"].setdefault(pname, {})[kind] = st
        m = summary["results"][pname]["heavy"][60]
        ok.append(m["n"] >= 8 and m["spread"] > 0 and m["hit"] >= 0.60 if m["n"] else False)
        summary["checks"][pname] = {"n": m["n"], "pass": ok[-1]}
    summary["decision"] = "supported" if all(ok) else "partial" if any(ok) else "not_supported"
    summary["heavyWindows"] = [{"end": r["end"], "foreign_bn": round(r["foreign_bn"]), **{f"spread{h}": r["res"][h]["q5"] - r["res"][h]["q1"] for h in r["res"]}} for r in rows if r["heavy"]]
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"decision": summary["decision"], "checks": summary["checks"], "results": summary["results"]}, ensure_ascii=False))


if __name__ == "__main__":
    if sys.argv[1] == "dates":
        main_dates(*sys.argv[2:4])
    else:
        main_run(*sys.argv[2:6])
