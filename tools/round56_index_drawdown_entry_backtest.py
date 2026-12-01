#!/usr/bin/env python3
"""第 56 輪：加權報酬指數「離高點跌超過 10%」之後買進，有沒有比平常買好；之後再跌到 −20% 有多常見；分批買有沒有比一次買好。
擁有者 2026-12-01 21:41「繼續支持」（參考「大叔美股筆記」2026-11 文章：十份資金布局法第一階段「指數已跌破高點 10%」；
文章另一個條件「本益比低於 5 年與 10 年均值」我們沒有市場本益比歷史，這輪不測，照實註明）。
規則在看結果前寫定（REGISTERED_AT）。

用法：python3 -I tools/round56_index_drawdown_entry_backtest.py <報酬指數 url-probe 資料夾,...> <輸出資料夾>

一、資料：證交所「發行量加權股價報酬指數」（MFI94U，含股利）每日收盤，2006-01-02～2026-11-27（同第 53 輪）。

二、大跌段（事先寫定）
- 回檔＝收盤 ÷ 當天以前（含）最高收盤 − 1。
- 一段大跌從「回檔第一次 ≤ −10%」那天開始（觸發日），到指數創新高那天結束；結束之後才可能有下一段。
- 每段記：觸發日、觸發後最深回檔、有沒有再跌到 −20%／−30%、觸發後 60／120／250 個交易日報酬（沒有那麼多天的標「未滿」，不算進平均）。

三、比較
- 平常：所有交易日買進的 60／120／250 日報酬平均（同一段期間）。
- 一次買 vs 分批買（每一段）：一次買＝觸發日收盤全部買；分批買＝觸發日起每 10 個交易日買 1/5，共 5 次（約兩個月買完）。
  兩者都看「觸發日後第 250 個交易日」的價值 ÷ 投入金額 − 1。

四、事先寫定的判斷（樣本很少，只當描述）
- 分 2006–2015、2016–（依觸發日）。任一段少於 3 次大跌 →「樣本不足」，不判斷那一段。
- A「跌超過 10% 後買比平常好」：判斷得了的每一段，觸發日的 250 日報酬平均 > 平常的 250 日報酬平均 → 支持。
- B「分批比一次好」：全部大跌段裡，分批的 250 日結果贏一次買的次數超過一半，而且平均差 > 0 → 支持。
- 再跌到 −20% 的比例只列數字（文章說「第一次跌破 10% 之後再出現更低點是常態」，這裡量化）。
- 結果只寫進 gate-probe；網站要擁有者看過、同意後才加。
"""
import datetime as dt
import json
import statistics
import sys
from pathlib import Path

D = dt.date
REGISTERED_AT = "2026-12-01 21:43 台北"
SPLIT = D(2016, 1, 1)
HORIZONS = (60, 120, 250)


def load_return_index(folders):
    out = {}
    for folder in folders.split(","):
        p = Path(folder)
        for line in (p / "index.jsonl").read_text().splitlines():
            meta = json.loads(line)
            j = json.loads((p / f"{meta['n']}.body").read_text())
            if j.get("stat") != "OK":
                raise SystemExit(f"報酬指數回應不正常：{meta['url']} stat={j.get('stat')!r}")
            for r in j.get("data") or []:
                y, m, d = r[0].strip().split("/")
                out[D(int(y) + 1911, int(m), int(d))] = float(r[1].replace(",", ""))
    return out


def main(folders, out):
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    tri = load_return_index(folders)
    days = sorted(tri); v = [tri[d] for d in days]; n = len(days)
    peak, dd = [], []
    m = 0.0
    for x in v:
        m = max(m, x); peak.append(m); dd.append(x / m - 1)
    fwd = lambda i, h: v[i + h] / v[i] - 1 if i + h < n else None  # noqa: E731
    episodes, i = [], 0
    while i < n:
        if dd[i] <= -0.10:
            start = i
            j = i
            while j + 1 < n and v[j + 1] < peak[i]:
                j += 1
            end = j + 1 if j + 1 < n else None   # 創新高那天
            seg = dd[start:(end if end is not None else n)]
            low = min(seg)
            lump = fwd(start, 250)
            buys = [start + 10 * k for k in range(5)]
            staged = None
            if start + 250 < n and all(b < n for b in buys):
                staged = statistics.fmean(v[start + 250] / v[b] for b in buys) - 1
            episodes.append({"trigger": days[start].isoformat(), "peak": days[max(k for k in range(start + 1) if v[k] == peak[start])].isoformat(),
                             "end": days[end].isoformat() if end is not None else None, "deepest": low,
                             "reach20": low <= -0.20, "reach30": low <= -0.30,
                             **{f"r{h}": fwd(start, h) for h in HORIZONS}, "lump250": lump, "staged250": staged})
            i = end if end is not None else n
        else:
            i += 1
    summary = {"registeredAt": REGISTERED_AT, "first": days[0].isoformat(), "last": days[-1].isoformat(), "episodes": episodes, "parts": {}}
    checks = {}
    for pname, lo, hi in (("2006-2015", D(1900, 1, 1), SPLIT), ("2016-", SPLIT, D(2100, 1, 1))):
        eps = [e for e in episodes if lo <= D.fromisoformat(e["trigger"]) < hi]
        base = {h: [fwd(k, h) for k in range(n) if lo <= days[k] < hi and fwd(k, h) is not None] for h in HORIZONS}
        part = {"episodes": len(eps), "reach20": sum(e["reach20"] for e in eps), "reach30": sum(e["reach30"] for e in eps),
                **{f"trigger_mean_{h}": statistics.fmean(x) if (x := [e[f"r{h}"] for e in eps if e[f"r{h}"] is not None]) else None for h in HORIZONS},
                **{f"all_days_mean_{h}": statistics.fmean(base[h]) if base[h] else None for h in HORIZONS},
                **{f"trigger_count_{h}": sum(e[f"r{h}"] is not None for e in eps) for h in HORIZONS}}
        summary["parts"][pname] = part
        if part["trigger_count_250"] < 3:
            checks[pname] = {"result": "insufficient", "n": part["trigger_count_250"]}
        else:
            checks[pname] = {"result": "better" if part["trigger_mean_250"] > part["all_days_mean_250"] else "not_better",
                             "trigger_mean_250": part["trigger_mean_250"], "all_days_mean_250": part["all_days_mean_250"], "n": part["trigger_count_250"]}
    judged = [c for c in checks.values() if c["result"] != "insufficient"]
    decision_a = "insufficient_sample" if not judged else "supported" if all(c["result"] == "better" for c in judged) else "not_supported"
    pairs = [(e["staged250"], e["lump250"]) for e in episodes if e["staged250"] is not None and e["lump250"] is not None]
    wins = sum(s > l for s, l in pairs)
    decision_b = "insufficient_sample" if len(pairs) < 3 else "supported" if wins > len(pairs) / 2 and statistics.fmean(s - l for s, l in pairs) > 0 else "not_supported"
    summary["checks"] = {"A": checks, "B": {"episodes": len(pairs), "staged_wins": wins, "mean_diff": statistics.fmean(s - l for s, l in pairs) if pairs else None}}
    summary["decision"] = {"A_after_10pct_drop_better": decision_a, "B_staged_better_than_lump": decision_b}
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"decision": summary["decision"], "checks": summary["checks"], "episodes": len(episodes)}, ensure_ascii=False))


if __name__ == "__main__":
    main(*sys.argv[1:3])
