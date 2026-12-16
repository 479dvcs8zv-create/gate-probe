#!/usr/bin/env python3
"""第 78 輪回測用：一般產業上市／上櫃公司的歷史現金流量表（只留營業現金流與取得不動產、廠房及設備）。

用法：python3 -I build_cashflow_dataset.py <t163sb04 原始頁資料夾> <輸出資料夾> <最多執行分鐘>
- 公司名單＝t163sb04 綜合損益表彙總 2013～2026 一般產業格式表格出現過的 4 碼代號（同第 47 輪）。
- 來源：FinMind 公開 API（不用金鑰）https://api.finmindtrade.com/api/v4/data?dataset=TaiwanStockCashFlowsStatement&data_id={代號}&start_date=2012-01-01
  （2026-12-16 url-probe 49685665646 實測 200；網站財報品質卡用同一個資料集）。
- 只保留 type＝CashFlowsFromOperatingActivities、NetCashInflowFromOperatingActivities、PropertyAndPlantAndEquipment；
  數字是年度累計，單季由回測程式自己算。資料是現在的版本（含事後更正），回測須註明。
- 每次請求間隔 12 秒（未註冊每小時約 300 次）；被限流就等 10 分鐘再試，最多 6 次。可接續：已抓過的代號不再抓。
- 超過指定分鐘就停下並寫出已完成部分（下一次執行接續）。輸出 cashflow.csv.gz 與 files.csv（每檔狀態、筆數、SHA-256）。
"""
import csv
import gzip
import hashlib
import io
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from round47_gross_margin_backtest import parse_page  # noqa: E402

URL = "https://api.finmindtrade.com/api/v4/data?dataset=TaiwanStockCashFlowsStatement&data_id={c}&start_date=2012-01-01"
KEEP = {"CashFlowsFromOperatingActivities", "NetCashInflowFromOperatingActivities", "PropertyAndPlantAndEquipment"}
UA = {"User-Agent": "Mozilla/5.0 (gate-probe research)"}


def fetch(code):
    for attempt in range(7):
        try:
            with urllib.request.urlopen(urllib.request.Request(URL.format(c=code), headers=UA), timeout=60) as r:
                body = r.read()
            j = json.loads(body)
            if j.get("status") == 200:
                return body, j.get("data", [])
            print(code, "status", j.get("status"), j.get("msg"), flush=True)
        except (urllib.error.URLError, TimeoutError, ValueError) as e:
            print(code, "error", repr(e)[:200], flush=True)
        if attempt < 6:
            time.sleep(600)
    return None, None


def save(out, rows, files):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["code", "date", "type", "value"])
    w.writerows(sorted(rows))
    with gzip.open(out / "cashflow.csv.gz", "wt", newline="") as f:
        f.write(buf.getvalue())
    with open(out / "files.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["code", "status", "rows", "sha256", "fetched_at"])
        w.writerows(sorted(files.values()))


def main(raw, out, minutes):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    deadline = time.time() + float(minutes) * 60
    codes = set()
    for p in sorted(Path(raw).glob("*-*-*.html.gz")):
        with gzip.open(p, "rb") as f:
            codes |= set(parse_page(f.read()))
    rows, files = [], {}
    if (out / "cashflow.csv.gz").exists():
        with gzip.open(out / "cashflow.csv.gz", "rt", newline="") as f:
            rows = [tuple(r) for r in list(csv.reader(f))[1:]]
    if (out / "files.csv").exists():
        with open(out / "files.csv", newline="") as f:
            files = {r[0]: tuple(r) for r in list(csv.reader(f))[1:] if r[1] == "ok"}
    todo = sorted(codes - set(files))
    print(len(codes), "codes;", len(todo), "to fetch", flush=True)
    for k, code in enumerate(todo):
        if time.time() > deadline:
            print("time budget reached", flush=True)
            break
        body, data = fetch(code)
        if body is None:
            files[code] = (code, "failed", "0", "", time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
            break  # 一直被限流就停，下次接續
        kept = [(code, r["date"], r["type"], repr(float(r["value"]))) for r in data if r.get("type") in KEEP and r.get("value") is not None]
        rows.extend(kept)
        files[code] = (code, "ok", str(len(kept)), hashlib.sha256(body).hexdigest(), time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
        if k % 50 == 0:
            save(out, rows, files)
            print(k, code, len(kept), flush=True)
        time.sleep(12)
    save(out, rows, files)
    print("done", sum(1 for v in files.values() if v[1] == "ok"), "of", len(codes), flush=True)


if __name__ == "__main__":
    main(*sys.argv[1:4])
