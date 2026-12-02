#!/usr/bin/env python3
"""第 60 輪：四種總體經濟情境（經濟成長／萎縮 × 通膨降溫／升溫），台股在各情境的表現是不是照文章排。
擁有者 2026-12-02 08:09「裡面有一張圖表…最喜歡的環境 因該是可列入考慮」（「大叔美股筆記」四種情境：金髮女孩最有利、
過熱震盪、衰退等政策、停滯性通膨最不利）。規則在看結果前寫定（REGISTERED_AT）。

用法：python3 -I tools/round60_macro_regime_backtest.py <url-probe 資料夾（FRED 月資料）> <報酬指數資料夾,...> <輸出資料夾>

一、怎麼分情境（事先寫定；只用當時已公布的資料）
- 經濟：芝加哥聯準會全國活動指數三個月平均（CFNAIMA3）> 0 → 成長（高於長期趨勢）；≤ 0 → 萎縮／放緩。
  M 月的值從 M＋2 月 1 日起才用（實際約在 M＋1 月下旬公布，保守多等）。注意：FRED 給的是修正後的數字，不是當時第一次公布的值，須註明。
- 通膨：美國核心 CPI（CPILFESL）年增率，M 月比 M−3 月高 → 升溫；不高 → 降溫。M 月的值從 M＋1 月 20 日起才用。
- 四格：成長＋降溫＝金髮女孩；成長＋升溫＝過熱；萎縮＋降溫＝衰退；萎縮＋升溫＝停滯性通膨。
- 只列數字：通膨改用核心 PCE（PCEPILFE，M＋2 月 1 日起才用）；經濟改用工業生產（INDPRO）年增 > 0。

二、台股結果（加權股價報酬指數，含股利；台股日 t 用 t 前一天就知道的情境，報酬算 t 當天）
- 每個情境：天數、在那個情境期間的年化報酬（日報酬平均 × 250）、之後 60 個交易日內再跌一成的機率。
- 分 2006–2015、2016–2026-11。

三、事先寫定的判斷
- 某情境在某段少於 120 個交易日 → 那格在那段不判斷。
- 判斷得了的每一段都滿足「金髮女孩年化報酬 > 全期平均」而且「停滯性通膨年化報酬 < 全期平均」→ 支持文章的排序。
  只有其中一半成立 → 部分支持；都不成立 → 不支持。
- 網站怎麼用：支持或部分支持 → 大盤區顯示「目前情境」和歷史上那一格的台股年化報酬、再跌一成機率；不支持 → 只顯示目前情境和兩個數字（CFNAI、核心 CPI 年增變化），不說好壞。
- 結果只寫進 gate-probe；網站要擁有者看過、同意後才改。
"""
import csv
import datetime as dt
import json
import statistics
import sys
from bisect import bisect_right
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from round53_macro_tail_backtest import load_return_index  # noqa: E402

REGISTERED_AT = "2026-12-02 08:10 台北"
D = dt.date
NAMES = {(True, False): "金髮女孩", (True, True): "過熱", (False, False): "衰退", (False, True): "停滯性通膨"}


def load_fred(folder):
    p = Path(folder); out = {}
    for line in (p / "index.jsonl").read_text().splitlines():
        m = json.loads(line); b = p / f"{m['n']}.body"
        if m.get("http_status") != "200" or not b.exists():
            continue
        sid = m["url"].split("id=")[1].split("&")[0]; rows = []
        for r in csv.DictReader(b.read_text().splitlines()):
            try:
                rows.append((D.fromisoformat(r.get("observation_date") or r["DATE"]), float(r[sid])))
            except (KeyError, TypeError, ValueError):
                pass
        out[sid] = sorted(rows)
    return out


def shift(d, months, day):
    k = d.year * 12 + d.month - 1 + months
    return D(k // 12, k % 12 + 1, day)


def yoy(rows):
    by = {d: v for d, v in rows}
    return sorted((d, v / by[shift(d, -12, 1)] - 1) for d, v in rows if shift(d, -12, 1) in by)


def series_signal(rows, avail_months, avail_day, fn):
    """回傳 [(可用日, 訊號)]。"""
    return sorted((shift(d, avail_months, avail_day), fn(i, rows)) for i, (d, _) in enumerate(rows))


def main(fred_folder, tri_folders, out):
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    fred = load_fred(fred_folder); tri = load_return_index(tri_folders)
    cpi_y = yoy(fred["CPILFESL"]); pce_y = yoy(fred["PCEPILFE"]); ip_y = yoy(fred["INDPRO"])
    growth = series_signal(fred["CFNAIMA3"], 2, 1, lambda i, r: r[i][1] > 0)
    # 和「3 個月前」比要照日期找（2026-12-02 修正：原本照位置往回 3 筆；2025-10 核心 CPI 因美國政府停擺沒有公布，
    # 位置法會讓 2025-11～2026-01 和 4 個月前比。改成照日期，3 個月前沒有值就算沒資料）。
    def vs3(r):
        m = dict(r)
        return lambda i, rr: (m[rr[i][0]] > m[shift(rr[i][0], -3, 1)]) if shift(rr[i][0], -3, 1) in m else None
    infl = series_signal(cpi_y, 1, 20, vs3(cpi_y))
    infl_pce = series_signal(pce_y, 2, 1, vs3(pce_y))
    growth_ip = series_signal(ip_y, 2, 1, lambda i, r: r[i][1] > 0)

    def at(sig, t):
        k = bisect_right([a for a, _ in sig], t) - 1
        return sig[k][1] if k >= 0 else None

    days = [d for d in sorted(tri) if D(2006, 1, 1) <= d]; tv = [tri[d] for d in days]; n = len(days)
    dd10 = [min(tv[i + 1:i + 61]) / tv[i] - 1 <= -0.10 if i + 60 < n else None for i in range(n)]
    variants = {"main": (growth, infl), "pce": (growth, infl_pce), "indpro": (growth_ip, infl)}
    summary = {"registeredAt": REGISTERED_AT, "first": days[0].isoformat(), "last": days[-1].isoformat(), "variants": {}, "checks": {}}
    for vname, (g, f) in variants.items():
        reg = [None] * n
        for i in range(1, n):
            a, b = at(g, days[i - 1]), at(f, days[i - 1])
            reg[i] = None if a is None or b is None else NAMES[(a, b)]
        res = {}
        for pname, lo, hi in (("2006-2015", D(1900, 1, 1), D(2016, 1, 1)), ("2016-", D(2016, 1, 1), D(2100, 1, 1))):
            ids = [i for i in range(1, n) if lo <= days[i] < hi and reg[i] is not None]
            allr = statistics.fmean(tv[i] / tv[i - 1] - 1 for i in ids) * 250
            row = {"all_annual": allr, "days": len(ids)}
            for nm in NAMES.values():
                s = [i for i in ids if reg[i] == nm]
                row[nm] = {"days": len(s), "annual": statistics.fmean(tv[i] / tv[i - 1] - 1 for i in s) * 250 if s else None,
                           "p_dd10": statistics.fmean(dd10[i] for i in s if dd10[i] is not None) if any(dd10[i] is not None for i in s) else None}
            res[pname] = row
        summary["variants"][vname] = res
        last = max(i for i in range(n) if reg[i] is not None)
        summary["variants"][vname]["latest"] = {"date": days[last].isoformat(), "regime": reg[last]}
    gold, stag = [], []
    for pname in ("2006-2015", "2016-"):
        r = summary["variants"]["main"][pname]
        if r["金髮女孩"]["days"] >= 120:
            gold.append(r["金髮女孩"]["annual"] > r["all_annual"])
        if r["停滯性通膨"]["days"] >= 120:
            stag.append(r["停滯性通膨"]["annual"] < r["all_annual"])
    summary["checks"] = {"goldilocks_above_avg": gold, "stagflation_below_avg": stag}
    ok_g = bool(gold) and all(gold); ok_s = bool(stag) and all(stag)
    summary["decision"] = "supported" if ok_g and ok_s else "partial" if ok_g or ok_s else "not_supported"
    cf = fred["CFNAIMA3"][-1]; cy = cpi_y[-1]; cy3 = next((x for x in cpi_y if x[0] == shift(cy[0], -3, 1)), (shift(cy[0], -3, 1), None))
    summary["latest_inputs"] = {"CFNAIMA3": [cf[0].isoformat(), cf[1]], "core_cpi_yoy": [cy[0].isoformat(), cy[1]], "core_cpi_yoy_3m_ago": [cy3[0].isoformat(), cy3[1]],
                                "core_pce_yoy": [pce_y[-1][0].isoformat(), pce_y[-1][1]], "indpro_yoy": [ip_y[-1][0].isoformat(), ip_y[-1][1]]}
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"decision": summary["decision"], "checks": summary["checks"], "latest": summary["variants"]["main"]["latest"], "inputs": summary["latest_inputs"]}, ensure_ascii=False))


if __name__ == "__main__":
    main(*sys.argv[1:4])
