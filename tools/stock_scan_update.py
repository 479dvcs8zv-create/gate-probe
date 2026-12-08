#!/usr/bin/env python3
"""選股搜尋器的每日補資料小工具（官方公開資料、唯讀 GET、不用金鑰、每次請求間隔 4 秒）。

用法：
  python3 -I tools/stock_scan_update.py days <twse-cache 資料夾> [往回幾個月，預設 2]
      重抓證交所 MI_5MINS_HIST 最近幾個月（含本月）的月檔。build_stock_prices.py 用這些月檔決定要抓哪些交易日；
      月檔沒更新，股價就不會往後補（2026-12-08 實查：快取停在 10/22，補抓 run 抓到 0 天）。
  python3 -I tools/stock_scan_update.py exrights <stock-prices 資料夾>
      抓今年的 TWT49U 除權除息計算結果表，只替換 twse-exrights.csv 裡今年的列（build_twse_exrights.py 會整檔覆寫，所以不用它）。
  python3 -I tools/stock_scan_update.py names <twse-cache 資料夾> <輸出 names.json>
      用最新交易日的 MI_INDEX（上市）與 dailyQuotes（上櫃）取得 4 碼普通股的名稱。
"""
import csv
import datetime as dt
import hashlib
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

UA = {"User-Agent": "Mozilla/5.0 (gate-probe research)", "Accept": "application/json"}
CODE = re.compile(r"^[1-9]\d{3}$")
TPE = dt.timezone(dt.timedelta(hours=8))


def get(url):
    for attempt in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=90) as r:
                return r.read()
        except Exception:  # noqa: BLE001
            if attempt == 2:
                raise
            time.sleep(6)


def strip(s):
    return re.sub(r"<[^>]+>", "", str(s)).strip()


def days(cache, back="2"):
    cache = Path(cache); cache.mkdir(parents=True, exist_ok=True)
    today = dt.datetime.now(TPE).date()
    y, m = today.year, today.month
    months = []
    for _ in range(int(back)):
        months.append((y, m))
        y, m = (y, m - 1) if m > 1 else (y - 1, 12)
    for y, m in reversed(months):
        body = get(f"https://www.twse.com.tw/rwd/zh/TAIEX/MI_5MINS_HIST?date={y}{m:02d}01&response=json")
        j = json.loads(body)
        if j.get("stat") != "OK" or not j.get("data"):
            print(f"{y}-{m:02d}: stat={j.get('stat')!r}，不覆寫", flush=True)
        else:
            (cache / f"MI_5MINS_HIST_{y}{m:02d}.json").write_bytes(body)
            print(f"{y}-{m:02d}: {len(j['data'])} 天，最後 {j['data'][-1][0]}", flush=True)
        time.sleep(4)


def exrights(folder):
    folder = Path(folder)
    y = dt.datetime.now(TPE).year
    body = get(f"https://www.twse.com.tw/rwd/zh/exRight/TWT49U?startDate={y}0101&endDate={y}1231&response=json")
    j = json.loads(body)
    if j.get("stat") != "OK":
        print(f"TWT49U stat={j.get('stat')!r}，不更新", flush=True)
        return
    f = [x.strip() for x in j["fields"]]
    ix = {k: f.index(k) for k in ("資料日期", "股票代號", "除權息前收盤價", "除權息參考價", "權值+息值", "權/息")}
    new = []
    for r in j.get("data") or []:
        code = str(r[ix["股票代號"]]).strip()
        if not CODE.match(code):
            continue
        mm = re.fullmatch(r"(\d+)年(\d+)月(\d+)日", str(r[ix["資料日期"]]).strip())
        date = f"{int(mm[1]) + 1911:04d}-{int(mm[2]):02d}-{int(mm[3]):02d}"
        new.append([date, code, str(r[ix["除權息前收盤價"]]).replace(",", ""), str(r[ix["除權息參考價"]]).replace(",", ""),
                    str(r[ix["權值+息值"]]).replace(",", ""), str(r[ix["權/息"]]).strip()])
    path = folder / "twse-exrights.csv"
    with open(path, newline="") as fh:
        rd = csv.reader(fh); head = next(rd); old = [r for r in rd if not r[0].startswith(f"{y}-")]
    if not new:
        print("今年沒有資料列，不更新", flush=True)
        return
    with open(path, "w", newline="") as fh:
        w = csv.writer(fh); w.writerow(head); w.writerows(sorted(old + new))
    lp = folder / "twse-exrights-files.csv"
    with open(lp, newline="") as fh:
        rd = csv.reader(fh); lh = next(rd); log = [r for r in rd if r[0] != str(y)]
    log.append([str(y), str(len(new)), hashlib.sha256(body).hexdigest(), str(len(body))])
    with open(lp, "w", newline="") as fh:
        w = csv.writer(fh); w.writerow(lh); w.writerows(sorted(log))
    print(f"{y}: {len(new)} 筆", flush=True)


def latest_day(cache):
    ds = []
    for p in Path(cache).glob("MI_5MINS_HIST_*.json"):
        for r in json.loads(p.read_text()).get("data", []):
            a, b, c = r[0].strip().split("/")
            ds.append(dt.date(int(a) + 1911, int(b), int(c)))
    return max(ds)


def names(cache, out):
    d = latest_day(cache)
    ymd = d.strftime("%Y%m%d")
    res = {}
    try:
        j = json.loads(get(f"https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX?date={ymd}&type=ALLBUT0999&response=json"))
        for t in j.get("tables", []):
            f = t.get("fields") or []
            if "證券代號" in f and "證券名稱" in f:
                a, b = f.index("證券代號"), f.index("證券名稱")
                for r in t.get("data") or []:
                    if CODE.match(strip(r[a])):
                        res[strip(r[a])] = strip(r[b])
    except Exception as e:  # noqa: BLE001
        print(f"上市名稱失敗：{e!r}", flush=True)
    time.sleep(4)
    try:
        j = json.loads(get(f"https://www.tpex.org.tw/www/zh-tw/afterTrading/dailyQuotes?date={d.year}/{d.month:02d}/{d.day:02d}&response=json"))
        t = j["tables"][0]; f = [x.strip() for x in t["fields"]]
        a, b = f.index("代號"), f.index("名稱")
        for r in t.get("data") or []:
            if CODE.match(strip(r[a])):
                res[strip(r[a])] = strip(r[b])
    except Exception as e:  # noqa: BLE001
        print(f"上櫃名稱失敗：{e!r}", flush=True)
    old = {}
    if Path(out).exists():
        old = json.loads(Path(out).read_text(encoding="utf-8"))
    old.update(res)  # 當天沒成交的舊名稱保留
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text(json.dumps(dict(sorted(old.items())), ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{d}: 名稱 {len(res)} 檔（累計 {len(old)}）", flush=True)


if __name__ == "__main__":
    cmd, *args = sys.argv[1:]
    {"days": days, "exrights": exrights, "names": names}[cmd](*args)
