#!/usr/bin/env python3
"""選股搜尋器用：全部上市／上櫃公司的股利分派公告（公開資訊觀測站「公司股利分派公告資料彙總表」t108sb27）。
擁有者 2026-12-08 19:35「有辦法抓到近5年的配息率嗎」、19:36「所有個股 近五年的配息率」。

用法：python3 -I tools/build_dividends.py <輸出資料夾> <起始民國年> <結束民國年>
- 網址：https://mopsov.twse.com.tw/mops/web/ajax_t108sb27?encodeURIComponent=1&step=1&firstin=1&off=1&isQuery=Y&TYPEK={sii|otc}&year={民國年}
  （2026-12-08 url-probe 48051336693 實測 sii 113 年：HTTP 200、一頁全部公司。）year＝公告年度，不是股利所屬年度。
- 只留 4 碼普通股；每列存：公告年、市場、代號、名稱、股利所屬期間、盈餘現金股利、公積現金、盈餘配股、公積配股、除息交易日、公告日期。
- 每次請求間隔 4 秒、失敗重試 3 次；原始頁存 raw/{market}-{year}.html.gz，解析結果 dividends.csv.gz（整檔重寫，可重跑）。
- 已存的原始頁不再重抓，但最近兩個公告年度每次都重抓（還會有新公告）。
"""
import csv
import datetime as dt
import gzip
import hashlib
import html
import re
import sys
import time
import urllib.request
from pathlib import Path

UA = {"User-Agent": "Mozilla/5.0 (gate-probe research)"}
URL = "https://mopsov.twse.com.tw/mops/web/ajax_t108sb27?encodeURIComponent=1&step=1&firstin=1&off=1&isQuery=Y&TYPEK={m}&year={y}"
CODE = re.compile(r"^[1-9]\d{3}$")
COLS = ["ann_year", "market", "code", "name", "period", "cash_earnings", "cash_reserve", "stock_earnings", "stock_reserve", "ex_div_date", "ann_date"]


def fetch(url):
    for attempt in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120) as r:
                return r.read()
        except Exception:  # noqa: BLE001
            if attempt == 2:
                raise
            time.sleep(10 * (attempt + 1))


def cl(c):
    return html.unescape(re.sub(r"<[^>]+>", "", c)).replace("\xa0", " ").strip()


def num(s):
    s = s.replace(",", "").strip()
    try:
        return float(s) if s else 0.0
    except ValueError:
        return 0.0


def parse(body, year, market):
    s = body.decode("utf-8", "replace")
    out = []
    for t in re.findall(r"<table.*?</table>", s, re.S | re.I):
        rows = re.findall(r"<tr.*?</tr>", t, re.S | re.I)
        for r in rows:
            c = [cl(x) for x in re.findall(r"<td[^>]*>(.*?)</td>", r, re.S | re.I)]
            # 欄位（2026-12-08 實測）：0 代號 1 名稱 2 股利所屬期間 3 權利分派基準日 4 盈餘轉增資配股 5 公積轉增資配股 6 除權交易日
            # 7 盈餘分配之現金股利 8 公積發放之現金 9 特別股現金股利 10 除息交易日 11 現金股利發放日 … 16 公告日期
            if len(c) < 17 or not CODE.match(c[0]):
                continue
            out.append([str(year), market, c[0], c[1], c[2], num(c[7]), num(c[8]), num(c[4]), num(c[5]), c[10], c[16]])
    return out


def main(out, y0, y1):
    out = Path(out); (out / "raw").mkdir(parents=True, exist_ok=True)
    y0, y1 = int(y0), int(y1)
    now_roc = dt.date.today().year - 1911
    rows, log = [], []
    for y in range(y0, y1 + 1):
        for m in ("sii", "otc"):
            raw = out / "raw" / f"{m}-{y}.html.gz"
            if raw.exists() and y < now_roc - 1:
                body = gzip.decompress(raw.read_bytes())
            else:
                body = fetch(URL.format(m=m, y=y))
                raw.write_bytes(gzip.compress(body))
                time.sleep(4)
            got = parse(body, y, m)
            print(f"{m} {y}: {len(got)} 列", flush=True)
            log.append([m, y, len(got), hashlib.sha256(body).hexdigest(), len(body)])
            rows += got
    with gzip.open(out / "dividends.csv.gz", "wt", newline="") as f:
        w = csv.writer(f); w.writerow(COLS); w.writerows(rows)
    with open(out / "files.csv", "w", newline="") as f:
        w = csv.writer(f); w.writerow(["market", "ann_year", "rows", "sha256", "bytes"]); w.writerows(log)


if __name__ == "__main__":
    main(*sys.argv[1:])
