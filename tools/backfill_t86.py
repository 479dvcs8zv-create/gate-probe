#!/usr/bin/env python3
"""補抓證交所「三大法人買賣超日報」（T86）歷史，給第 66 輪用。擁有者 2026-12-02 20:12「3個都做」。

用法：python3 -I tools/backfill_t86.py <年> <輸出資料夾，例如 results/backtest-data/t86>
- 交易日照 results/backtest-data/stock-prices/twse-days.csv（status＝ok）。T86 從 2012-05-02 才有。
- 每天只存每檔股票的外資（含外資自營商）、投信買賣超股數：t86-<年>.csv.gz（date,code,foreign,trust）。
- 已經存過的日子不重抓（同一年的檔案重跑會接著補）。抓不到的日子記在 t86-<年>-missing.txt。
- 公開資料，不用金鑰。每次請求間隔 3.5 秒。
"""
import csv
import datetime as dt
import gzip
import io
import json
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
UA = "Mozilla/5.0 (gate-probe t86 backfill)"


def num(s):
    s = str(s).replace(",", "").strip()
    try:
        return int(float(s))
    except ValueError:
        return 0


def fetch(day):
    url = f"https://www.twse.com.tw/rwd/zh/fund/T86?date={day:%Y%m%d}&selectType=ALLBUT0999&response=json"
    for k in range(4):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=40) as r:
                return json.loads(r.read())
        except Exception:
            time.sleep(10 * (k + 1))
    return None


def parse(d):
    f = d.get("fields") or []
    fi = [i for i, n in enumerate(f) if "買賣超" in n and ("外資" in n or "外陸資" in n)]
    ti = [i for i, n in enumerate(f) if n.startswith("投信買賣超")]
    if not fi or len(ti) != 1:
        return None
    out = []
    for r in d.get("data") or []:
        code = str(r[0]).strip()
        if len(code) == 4 and code[0] in "123456789":
            out.append((code, sum(num(r[i]) for i in fi), num(r[ti[0]])))
    return out


def main(year, out):
    year = int(year); out = Path(out); out.mkdir(parents=True, exist_ok=True)
    days = [dt.date.fromisoformat(r.split(",")[0]) for r in (ROOT / "results/backtest-data/stock-prices/twse-days.csv").read_text().splitlines()[1:] if r.endswith(",ok")]
    days = [d for d in days if d.year == year and d >= dt.date(2012, 5, 2)]
    path = out / f"t86-{year}.csv.gz"; rows = []
    if path.exists():
        with gzip.open(path, "rt") as fh:
            rows = list(csv.reader(fh))[1:]
    have = {r[0] for r in rows}; missing = []
    for d in days:
        if d.isoformat() in have:
            continue
        data = fetch(d); time.sleep(3.5)
        parsed = parse(data) if data and data.get("stat") == "OK" else None
        if not parsed:
            missing.append(d.isoformat()); continue
        rows += [[d.isoformat(), c, str(a), str(b)] for c, a, b in parsed]
        if len(missing) > 30:
            break
    rows.sort()
    buf = io.StringIO(); w = csv.writer(buf); w.writerow(["date", "code", "foreign", "trust"]); w.writerows(rows)
    with gzip.open(path, "wt") as fh:
        fh.write(buf.getvalue())
    (out / f"t86-{year}-missing.txt").write_text("\n".join(missing) + ("\n" if missing else ""))
    print(json.dumps({"year": year, "days": len(days), "stored": len({r[0] for r in rows}), "missing": len(missing)}))


if __name__ == "__main__":
    main(*sys.argv[1:3])
