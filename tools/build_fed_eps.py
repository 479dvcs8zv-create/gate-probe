#!/usr/bin/env python3
"""回測用：聯邦基金利率（紐約聯準會 EFFR，含目標區間）＋標普 500 未來 12 個月本益比（FactSet Earnings Insight 週報）＋標普 500 收盤。
擁有者 2026-12-13 20:53「同時都做」。唯讀 GET，不用任何金鑰。

用法：python3 -I tools/build_fed_eps.py <輸出資料夾> [起始年]

輸出
- effr.csv：date, effr, target_from, target_to（紐約聯準會 API，每天一筆）
- spx.csv：date, close（Yahoo Finance ^GSPC 日收盤，價格指數）
- factset_pe.csv：report_date, url, forward_pe, eps_growth_note
  每個星期五試 FactSet 週報 PDF 的幾種網址，找到就用 pdftotext 讀出「forward 12-month P/E ratio ... is X」。
  公開 repo 只存數字與網址、PDF 的 SHA-256，不存報告全文（版權）。
- manifest.json：每個網址、狀態、筆數、失敗。
預估 EPS 之後用「報告前一個交易日的標普 500 收盤 ÷ 本益比」推算（週報的本益比通常是前一天收盤算的；回測時再逐份核對）。
"""
import datetime as dt
import hashlib
import json
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

UA = "Mozilla/5.0 (gate-probe research; contact via GitHub 479dvcs8zv-create/gate-probe)"
FACTSET = [
    "https://advantage.factset.com/hubfs/Website/Resources%20Section/Research%20Desk/Earnings%20Insight/EarningsInsight_{d}A.pdf",
    "https://advantage.factset.com/hubfs/Website/Resources%20Section/Research%20Desk/Earnings%20Insight/EarningsInsight_{d}.pdf",
    "https://www.factset.com/hubfs/Resources%20Section/Research%20Desk/Earnings%20Insight/EarningsInsight_{d}A.pdf",
    "https://www.factset.com/hubfs/Resources%20Section/Research%20Desk/Earnings%20Insight/EarningsInsight_{d}.pdf",
]
PE_RE = re.compile(r"forward\s+12-month\s+P/E\s+ratio\s+(?:for\s+the\s+S&P\s+500\s+)?(?:is|was)\s+([0-9]{1,2}\.[0-9])", re.I)


def get(url, tries=3, ok404=False):
    last = None
    for k in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if ok404 and e.code in (403, 404):
                return None
            last = e
        except Exception as e:  # noqa: BLE001
            last = e
        time.sleep(2 * (k + 1))
    raise RuntimeError(f"{url}: {last!r}")


def main(out, start_year=2005):
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    man = {"generated_at": dt.datetime.now(dt.timezone.utc).isoformat(), "failures": [], "counts": {}}
    today = dt.date.today()

    # 1 EFFR
    rows = {}
    for y in range(start_year, today.year + 1):
        url = f"https://markets.newyorkfed.org/api/rates/unsecured/effr/search.json?startDate={y}-01-01&endDate={y}-12-31"
        try:
            j = json.loads(get(url))
            for r in j.get("refRates", []):
                rows[r["effectiveDate"]] = (r.get("percentRate"), r.get("targetRateFrom"), r.get("targetRateTo"))
        except Exception as e:  # noqa: BLE001
            man["failures"].append({"source": "EFFR", "year": y, "error": repr(e)[:300]})
        time.sleep(1)
    with open(out / "effr.csv", "w") as f:
        f.write("date,effr,target_from,target_to\n")
        for d in sorted(rows):
            f.write(",".join([d] + ["" if v is None else str(v) for v in rows[d]]) + "\n")
    man["counts"]["effr"] = len(rows)

    # 2 S&P 500
    p1 = int(dt.datetime(start_year, 1, 1, tzinfo=dt.timezone.utc).timestamp()); p2 = int(time.time())
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/%5EGSPC?period1={p1}&period2={p2}&interval=1d"
    try:
        j = json.loads(get(url))["chart"]["result"][0]
        ts = j["timestamp"]; cl = j["indicators"]["quote"][0]["close"]
        with open(out / "spx.csv", "w") as f:
            f.write("date,close\n")
            n = 0
            for t, c in zip(ts, cl):
                if c is None:
                    continue
                d = (dt.datetime.fromtimestamp(t, dt.timezone.utc) - dt.timedelta(hours=5)).date()
                f.write(f"{d},{c:.2f}\n"); n += 1
        man["counts"]["spx"] = n
    except Exception as e:  # noqa: BLE001
        man["failures"].append({"source": "SPX", "error": repr(e)[:300]})

    # 3 FactSet weekly
    d = dt.date(2009, 1, 2)
    found = []; misses = 0; tried = 0
    with tempfile.TemporaryDirectory() as tmp:
        while d <= today:
            tag = d.strftime("%m%d%y"); hit = None
            for pat in FACTSET:
                url = pat.format(d=tag); tried += 1
                try:
                    body = get(url, tries=2, ok404=True)
                except Exception as e:  # noqa: BLE001
                    man["failures"].append({"source": "FactSet", "url": url, "error": repr(e)[:200]})
                    body = None
                time.sleep(0.4)
                if body and body[:4] == b"%PDF":
                    hit = (url, body); break
            if hit:
                url, body = hit
                pdf = Path(tmp) / "a.pdf"; pdf.write_bytes(body)
                txt = subprocess.run(["pdftotext", "-layout", str(pdf), "-"], capture_output=True, text=True).stdout
                txt1 = re.sub(r"\s+", " ", txt)
                m = PE_RE.search(txt1)
                found.append({"report_date": str(d), "url": url, "sha256": hashlib.sha256(body).hexdigest(),
                              "forward_pe": m.group(1) if m else "", "pe_snippet": m.group(0)[:90] if m else ""})
            else:
                misses += 1
            d += dt.timedelta(days=7)
    with open(out / "factset_pe.csv", "w") as f:
        f.write("report_date,url,sha256,forward_pe,pe_snippet\n")
        for r in found:
            f.write(",".join([r["report_date"], r["url"], r["sha256"], r["forward_pe"], '"' + r["pe_snippet"].replace('"', "'") + '"']) + "\n")
    man["counts"].update({"factset_reports": len(found), "factset_with_pe": sum(1 for r in found if r["forward_pe"]),
                          "factset_fridays_missing": misses, "factset_urls_tried": tried})
    (out / "manifest.json").write_text(json.dumps(man, ensure_ascii=False, indent=1))
    print(json.dumps(man["counts"], ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 2005)
