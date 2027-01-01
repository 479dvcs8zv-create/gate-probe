#!/usr/bin/env python3
"""每天算「目前階段」給網站顯示（v267）。擁有者 2026-12-02 08:15「重要要列出現在是什麼階段 這樣才好明白」。

輸出一個小 JSON（exports/market-stage/latest.json），網站讀它，再補上自己全市場掃描的市場廣度（T2）。
內容（全部只有數字和規則判定，沒有買賣建議）：
- 市場位置（照「大叔美股筆記」五階段的定義用數字判定；沒有回測，只描述位置）：台股加權指數、標普 500。
- 注意清單（第 59 輪，支持）：11 項門檻同第 59 輪；這裡算 10 項，T2 由網站補；附歷史「勾 N 項時之後 60 天再跌一成的機率」。
- 經濟情境（第 60 輪，部分支持）：CFNAIMA3 × 核心 CPI 年增 3 個月變化；附那一格的歷史年化與再跌一成機率；數字貼近分界線時標示「交界」。
- 美股轉折訊號（第 58 輪 A，支持但只有 10 次）：4 個條件成立幾個。
- 外資台指期淨空單（F3，只列數字）。
缺資料就寫 null，不補預設值；每一項都附資料日期。

用法：
  python3 -I tools/build_market_stage.py live <輸出 json>                       （GitHub Actions：從公開來源抓）
  python3 -I tools/build_market_stage.py probe <url-probe 資料夾,...> <輸出 json>   （本機：用已抓好的資料測試）
"""
import csv
import datetime as dt
import gzip
import io
import json
import statistics
import sys
import time
import urllib.parse
import urllib.request
from bisect import bisect_right
from pathlib import Path

D = dt.date
ROOT = Path(__file__).resolve().parents[1]
UA_FRED = {"User-Agent": "gate-probe-research/1.0 (+https://github.com/479dvcs8zv-create/gate-probe)", "Accept": "text/csv"}
UA_WEB = {"User-Agent": "Mozilla/5.0 (gate-probe research)"}
FRED_IDS = ["DGS10", "BAA10Y", "DTWEXBGS", "DEXTAUS", "VIXCLS", "CFNAIMA3", "CPILFESL", "PCEPILFE"]
# 2026-12-31 擁有者「做」：殖利率曲線（3 個月／2 年／30 年）與高收益債利差。ICE 高收益債在 FRED 只開放最近約 3 年，這幾條只抓近 3 年。
FRED_RECENT = ["DGS3MO", "DGS2", "DGS30", "BAMLH0A0HYM2"]
YAHOO = ["^TWII", "^GSPC", "^IXIC", "^SOX", "DX-Y.NYB"]   # 2027-01-01：ICE 美元指數（DXY）只給網站美元卡當參考


# ---------- 抓資料 ----------
def get(url, headers, tries=3):
    for k in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=40) as r:
                return r.read()
        except Exception:
            if k == tries - 1:
                raise
            time.sleep(3 * (k + 1))


def parse_fred(text, sid):
    rows = []
    for r in csv.DictReader(text.splitlines()):
        try:
            rows.append((D.fromisoformat(r.get("observation_date") or r["DATE"]), float(r[sid])))
        except (KeyError, TypeError, ValueError):
            pass
    return rows


def parse_yahoo(body, now=None, close_hours=7):
    """日資料；還沒收盤的當天那一根（開盤時間＋close_hours 小時還沒到）不要，避免拿到盤中價。"""
    res = json.loads(body)["chart"]["result"][0]
    now = now or dt.datetime.now(dt.timezone.utc).timestamp()
    return sorted({dt.datetime.fromtimestamp(t, dt.timezone.utc).date(): v for t, v in zip(res["timestamp"], res["indicators"]["quote"][0]["close"])
                   if v is not None and v > 0 and t + close_hours * 3600 <= now}.items())


def parse_foreign(rows, acc):
    for r in rows:
        if r.get("name") in ("Foreign_Investor", "Foreign_Dealer_Self"):
            d = D.fromisoformat(r["date"]); acc[d] = acc.get(d, 0.0) + float(r["buy"]) - float(r["sell"])


def parse_futures(rows, acc):
    for r in rows:
        if r.get("institutional_investors") == "外資":
            acc[D.fromisoformat(r["date"])] = r["long_open_interest_balance_volume"] - r["short_open_interest_balance_volume"]


def fred_api_csv(url):
    """2026-12-19：FRED 公開 CSV（fredgraph.csv）開始對 GitHub 排程回 403。有 FRED_API_KEY 時改走 FRED 官方 API，
    轉成同樣格式的 CSV（observation_date,<id>），下游解析與 source 欄位都不變；沒有金鑰就回 None，照舊抓公開 CSV。"""
    import json, os
    key = os.environ.get('FRED_API_KEY', '').strip()
    parts = urllib.parse.urlparse(url)
    if not key or parts.hostname != 'fred.stlouisfed.org' or parts.path != '/graph/fredgraph.csv':
        return None
    q = urllib.parse.parse_qs(parts.query); sid = q['id'][0]
    params = {'series_id': sid, 'api_key': key, 'file_type': 'json'}
    if q.get('cosd'): params['observation_start'] = q['cosd'][0]
    if q.get('coed'): params['observation_end'] = q['coed'][0]
    api = 'https://api.stlouisfed.org/fred/series/observations?' + urllib.parse.urlencode(params)
    last = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(api, headers={'Accept': 'application/json'}), timeout=30) as r:
                data = json.loads(r.read().decode('utf-8'))
            break
        except Exception as exc:
            detail = exc.read().decode('utf-8', 'replace')[:200] if hasattr(exc, 'read') else ''   # FRED 400 的原因寫在回應內容
            last = f'{exc} {detail}'.strip(); time.sleep(2 * (attempt + 1))
    else:
        raise ValueError('FRED API ' + sid + ': ' + str(last).replace(key, '***')[:120])
    return '\n'.join(['observation_date,' + sid] + [o['date'] + ',' + o['value'] for o in data.get('observations', [])]) + '\n'


def fetch_live(today):
    data = {"fred": {}, "yahoo": {}, "foreign": {}, "futures": {}, "errors": []}
    for sid in FRED_IDS:
        rows = []
        start = "2016-01-01" if sid not in ("CFNAIMA3", "CPILFESL", "PCEPILFE") else "2010-01-01"
        for a, b in ((start, "2021-12-31"), ("2022-01-01", today.isoformat())):
            try:
                url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}&cosd={a}&coed={b}"
                via_api = fred_api_csv(url)
                rows += parse_fred(via_api if via_api is not None else get(url, UA_FRED).decode(), sid)
            except Exception as e:
                data["errors"].append(f"FRED {sid} {a}: {str(e)[:80]}")
        data["fred"][sid] = sorted(set(rows))
    for sid in FRED_RECENT:
        try:
            url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}&cosd={(today - dt.timedelta(days=3 * 365 - 30)).isoformat()}&coed={today.isoformat()}"
            via_api = fred_api_csv(url)
            data["fred"][sid] = sorted(set(parse_fred(via_api if via_api is not None else get(url, UA_FRED).decode(), sid)))
        except Exception as e:
            data["errors"].append(f"FRED {sid}: {str(e)[:80]}")
            data["fred"][sid] = []
    p1 = int(dt.datetime(today.year - 2, 1, 1, tzinfo=dt.timezone.utc).timestamp()); p2 = int(dt.datetime(today.year + 1, 1, 1, tzinfo=dt.timezone.utc).timestamp())
    for s in YAHOO:
        try:
            data["yahoo"][s] = parse_yahoo(get(f"https://query1.finance.yahoo.com/v8/finance/chart/{s.replace('^', '%5E')}?period1={p1}&period2={p2}&interval=1d", UA_WEB), close_hours=5 if s == "^TWII" else 23 if s == "DX-Y.NYB" else 7)   # DXY 幾乎 24 小時交易，整天過完才算收盤
        except Exception as e:
            data["errors"].append(f"Yahoo {s}: {str(e)[:80]}")
    # 加權指數：用中繼站的證交所官方收盤（FMTQIK）蓋過 Yahoo 同一天的值、補上較新的日子，和網站大盤數字區一致。
    try:
        relay = json.loads(get("https://raw.githubusercontent.com/wcr0936531039-png/macro-relay-service/main/data/cross_market_snapshot.json", UA_WEB))
        merge_official_taiex(data, relay)
    except Exception as e:
        data["errors"].append(f"relay TAIEX: {str(e)[:80]}")
    # 中繼站一天只更新兩次（台北 14:43、06:43），當天收盤常要隔天早上才有；這裡直接讀證交所本月的官方收盤（同一個來源 FMTQIK）補上。
    try:
        merge_fmtqik(data, json.loads(get(f"https://www.twse.com.tw/rwd/zh/afterTrading/FMTQIK?date={today:%Y%m}01&response=json", UA_WEB)))
    except Exception as e:
        data["errors"].append(f"FMTQIK: {str(e)[:80]}")
    for y in range(today.year - 4, today.year + 1):
        try:
            parse_foreign(json.loads(get(f"https://api.finmindtrade.com/api/v4/data?dataset=TaiwanStockTotalInstitutionalInvestors&start_date={y}-01-01&end_date={y}-12-31", UA_WEB)).get("data") or [], data["foreign"])
        except Exception as e:
            data["errors"].append(f"FinMind foreign {y}: {str(e)[:80]}")
    # 全市場月營收（T3）：證交所、櫃買中心的公開彙總表（最新一個月；上市＋上櫃）。
    rev_rows = []
    for u in ("https://openapi.twse.com.tw/v1/opendata/t187ap05_L", "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap05_O"):
        try:
            rev_rows += json.loads(get(u, UA_WEB))
        except Exception as e:
            data["errors"].append(f"revenue {u.split('/')[2]}: {str(e)[:80]}")
    data["revenue_live"] = official_revenue_yoy(rev_rows)
    try:
        parse_futures(json.loads(get(f"https://api.finmindtrade.com/api/v4/data?dataset=TaiwanFuturesInstitutionalInvestors&data_id=TX&start_date={(today - dt.timedelta(days=60)).isoformat()}&end_date={today.isoformat()}", UA_WEB)).get("data") or [], data["futures"])
    except Exception as e:
        data["errors"].append(f"FinMind futures: {str(e)[:80]}")
    return data


def merge_official_taiex(data, relay):
    hist = (relay.get("markets") or {}).get("TWSE_TAIEX", {}).get("history") or []
    now = dt.datetime.now(dt.timezone.utc)
    tw = dict(data["yahoo"].get("^TWII", []))
    for r in hist:
        try:
            d = D.fromisoformat(r["date"]); v = float(r["value"])
            if v > 0 and dt.datetime.fromisoformat(r["available_at"].replace("Z", "+00:00")) <= now:
                tw[d] = v
        except (KeyError, TypeError, ValueError):
            pass
    data["yahoo"]["^TWII"] = sorted(tw.items())


def merge_fmtqik(data, d):
    if d.get("stat") != "OK":
        return
    tw = dict(data["yahoo"].get("^TWII", []))
    for r in d.get("data") or []:
        try:
            y, m, dd = str(r[0]).split("/"); v = float(str(r[4]).replace(",", ""))
            if v > 0:
                tw[D(int(y) + 1911, int(m), int(dd))] = v
        except (IndexError, TypeError, ValueError):
            pass
    data["yahoo"]["^TWII"] = sorted(tw.items())


def load_probe(folders):
    data = {"fred": {}, "yahoo": {}, "foreign": {}, "futures": {}, "errors": []}
    for folder in folders.split(","):
        p = Path(folder)
        for line in (p / "index.jsonl").read_text().splitlines():
            m = json.loads(line); b = p / f"{m['n']}.body"
            if m.get("http_status") != "200" or not b.exists():
                continue
            url = m["url"]
            if "fredgraph.csv" in url:
                sid = url.split("id=")[1].split("&")[0]
                data["fred"][sid] = sorted(set(data["fred"].get(sid, []) + parse_fred(b.read_text(), sid)))
            elif "finance.yahoo.com" in url:
                fetched = dt.datetime.fromisoformat(m["started_at"].replace("Z", "+00:00")).timestamp() if m.get("started_at") else None
                data["yahoo"][url.split("/chart/")[1].split("?")[0].replace("%5E", "^")] = parse_yahoo(b.read_bytes(), now=fetched)
            elif "TaiwanStockTotalInstitutionalInvestors" in url:
                parse_foreign(json.loads(b.read_text()).get("data") or [], data["foreign"])
            elif "TaiwanFuturesInstitutionalInvestors" in url:
                parse_futures(json.loads(b.read_text()).get("data") or [], data["futures"])
    return data


def official_revenue_yoy(rows):
    """證交所／櫃買月營收彙總表 → 全市場年增（當月合計 ÷ 去年同月合計 − 1；只算兩個都 > 0 的公司）。"""
    by = {}
    for r in rows:
        try:
            ym = str(r["資料年月"]); y, m = int(ym[:-2]) + 1911, int(ym[-2:])
            cur, last = float(r["營業收入-當月營收"]), float(r["營業收入-去年當月營收"])
        except (KeyError, TypeError, ValueError):
            continue
        if cur > 0 and last > 0 and 1 <= m <= 12:
            by.setdefault(f"{y:04d}-{m:02d}", []).append((cur, last))
    if not by:
        return None
    month = max(by, key=lambda k: len(by[k]))
    pairs = by[month]
    if len(pairs) < 500:
        return None
    return {"month": month, "value": sum(c for c, _ in pairs) / sum(l for _, l in pairs) - 1, "companies": len(pairs), "source": "證交所／櫃買中心月營收彙總表"}


def market_revenue_yoy(path):
    by = {}
    with gzip.open(path, "rt", newline="") as f:
        for r in csv.DictReader(f):
            try:
                by.setdefault(r["month"], {})[(r["market"], r["code"])] = float(r["revenue"])
            except ValueError:
                pass
    for m in sorted(by, reverse=True):
        y = f"{int(m[:4]) - 1}{m[4:]}"
        common = [k for k in by[m] if by.get(y, {}).get(k, 0) > 0]
        if len(common) >= 500:
            return {"month": m, "value": sum(by[m][k] for k in common) / sum(by[y][k] for k in common) - 1, "companies": len(common)}
    return None


# ---------- 計算（純函式） ----------
def last_on_or_before(rows, t, lag_days=0):
    """rows＝[(日期, 值)]；回傳台股日 t 時已可用（日期＋lag ≤ t）的筆數。"""
    return bisect_right([d + dt.timedelta(days=lag_days) for d, _ in rows], t)


def item(id_, label, threshold, value, date, on, unit=None):
    return {"id": id_, "label": label, "threshold": threshold, "value": value, "date": date.isoformat() if date else None, "on": on, "unit": unit}


def change(rows, k, h=20, pct=False):
    if k <= h:
        return None, None
    a, b = rows[k - 1][1], rows[k - 1 - h][1]
    return (a / b - 1 if pct else a - b), rows[k - 1][0]


def ma_below(rows, k, w):
    if k < w:
        return None, None, None
    m = sum(v for _, v in rows[k - w:k]) / w
    return rows[k - 1][1] < m, m, rows[k - 1][0]


def stage_position(rows, vix_rows=None):
    """五階段位置（只描述位置，未回測）。rows＝[(日期, 收盤)] 依日期排序，至少 250 筆。"""
    if len(rows) < 250:
        return {"code": None, "label": "資料不足", "facts": {"observations": len(rows)}}
    d = [r[0] for r in rows][-250:]; v = [r[1] for r in rows][-250:]; n = len(v); c = v[-1]
    ih = max(range(n), key=lambda i: (v[i], i)); H = v[ih]
    il = min(range(ih, n), key=lambda i: (v[i], -i)); L = v[il]
    ma = lambda w: sum(v[n - w:]) / w if n >= w else None  # noqa: E731
    m60, m240 = ma(60), ma(240)
    facts = {"date": d[-1].isoformat(), "close": c, "high": {"date": d[ih].isoformat(), "value": H}, "drawdownPct": (c / H - 1) * 100,
             "low": {"date": d[il].isoformat(), "value": L}, "lowDrawdownPct": (L / H - 1) * 100, "reboundPct": (c / L - 1) * 100,
             "ma60": m60, "ma240": m240, "sessionsSinceLow": n - 1 - il}
    if L / H - 1 > -0.10 or ih == n - 1:
        if c > m60 and c / H - 1 > -0.05:
            return {"code": 5, "label": "⑤ 趨勢回歸／正常", "facts": facts}
        return {"code": 0, "label": "回檔中（未達一成）", "facts": facts}
    # 這一段修正已經跌過一成，還沒回到前高
    if c > m60 and c > m240 and c / H - 1 > -0.05:
        return {"code": 5, "label": "⑤ 趨勢回歸", "facts": facts}
    recent_low = n - 1 - il <= 5
    big_drop = any(v[i] / v[i - 1] - 1 <= -0.03 for i in range(max(1, n - 5), n))
    vix_hi = None
    if vix_rows:
        k = last_on_or_before(vix_rows, d[-1], 1)
        vix_hi = vix_rows[k - 1][1] >= 30 if k else None
    if recent_low:
        if vix_hi or big_drop:
            return {"code": 2, "label": "② 出現恐慌", "facts": facts}
        return {"code": 1, "label": "① 持續下跌", "facts": facts}
    if c / L - 1 < 0.05:
        return {"code": 1, "label": "① 持續下跌", "facts": facts}
    # 回測守住：低點之後先反彈，再回落 ≥ 5%，回落的低點在低點 10 個交易日以後、而且沒破低點，現在收盤高於那個回落低點
    best = None
    for j in range(il + 1, n):
        peak = max(v[il:j + 1])
        if v[j] / peak - 1 <= -0.05 and j - il >= 10 and v[j] > L:
            best = j
    if best is not None and c > v[best]:
        facts["retest"] = {"date": d[best].isoformat(), "value": v[best]}
        return {"code": 4, "label": "④ 逐步築底", "facts": facts}
    return {"code": 3, "label": "③ 初步反彈", "facts": facts}


def build(data, revenue, today):
    F, Y = data["fred"], data["yahoo"]
    t = today
    items = []
    k = last_on_or_before(F.get("DGS10", []), t, 2); g1, d1 = change(F.get("DGS10", []), k)
    items.append(item("G1", "美國 10 年期殖利率 20 天急升", "≥ +0.25 個百分點", g1, d1, None if g1 is None else g1 >= 0.25, "百分點"))
    k = last_on_or_before(F.get("BAA10Y", []), t, 2); g2, d2 = change(F.get("BAA10Y", []), k)
    items.append(item("G2", "信用利差 20 天擴大（Moody's Baa）", "> +0.20 個百分點", g2, d2, None if g2 is None else g2 > 0.20, "百分點"))
    k = last_on_or_before(F.get("DTWEXBGS", []), t, 2); g3, d3 = change(F.get("DTWEXBGS", []), k, pct=True)
    items.append(item("G3", "美元 20 天走強（廣義美元指數）", "> +2%", None if g3 is None else g3 * 100, d3, None if g3 is None else g3 > 0.02, "%"))
    vix = F.get("VIXCLS", []); k = last_on_or_before(vix, t, 1)
    items.append(item("G4", "VIX", "> 25", vix[k - 1][1] if k else None, vix[k - 1][0] if k else None, None if not k else vix[k - 1][1] > 25))
    spx = Y.get("^GSPC", []); k = last_on_or_before(spx, t, 1); on, m, dd = ma_below(spx, k, 200)
    items.append(item("U1", "標普 500 在 200 日線下", "收盤 < 200 日線", None if m is None else spx[k - 1][1], dd, on, f"200 日線 {m:.2f}" if m else None))
    ndq = Y.get("^IXIC", []); k = last_on_or_before(ndq, t, 1); on, m, dd = ma_below(ndq, k, 50)
    items.append(item("U2", "那斯達克在 50 日線下", "收盤 < 50 日線", None if m is None else ndq[k - 1][1], dd, on, f"50 日線 {m:.2f}" if m else None))
    tw = Y.get("^TWII", []); k = last_on_or_before(tw, t, 0); on, m, dd = ma_below(tw, k, 60)
    items.append(item("T1", "加權指數在 60 日線下", "收盤 < 60 日線", None if m is None else tw[k - 1][1], dd, on, f"60 日線 {m:.2f}" if m else None))
    items.append(item("T2", "站上 60 日線的股票不到 4 成", "< 40%", None, None, None, "由網站全市場掃描提供"))
    items.append(item("T3", "全市場月營收年增轉負", "< 0%", None if revenue is None else revenue["value"] * 100, None if revenue is None else D.fromisoformat(revenue["month"] + "-01"),
                      None if revenue is None else revenue["value"] < 0, "%"))
    k = last_on_or_before(F.get("DEXTAUS", []), t, 2); f1, df1 = change(F.get("DEXTAUS", []), k, pct=True)
    items.append(item("F1", "新台幣 20 天急貶", "> 2%", None if f1 is None else f1 * 100, df1, None if f1 is None else f1 > 0.02, "%"))
    fd = sorted(d for d in data["foreign"] if d <= t); fv = [data["foreign"][d] for d in fd]
    f20 = [sum(fv[i - 19:i + 1]) for i in range(19, len(fv))]
    if len(f20) >= 751:
        cut = sorted(f20[-751:-1])[int(0.2 * 750)]  # 第 20 百分位（同第 59 輪的 np.percentile 近似；以排序第 150 筆）
        items.append(item("F2", "外資現貨 20 天大賣", "低於自己前 3 年的第 20 百分位", f20[-1] / 1e8, fd[-1], f20[-1] < cut, f"億元；門檻 {cut / 1e8:.0f} 億"))
    else:
        items.append(item("F2", "外資現貨 20 天大賣", "低於自己前 3 年的第 20 百分位", None, None, None, "資料不足"))
    fu = sorted(d for d in data["futures"] if d <= t)
    futures = {"date": fu[-1].isoformat(), "netContracts": data["futures"][fu[-1]], "over90k": data["futures"][fu[-1]] < -90000} if fu else None

    # 經濟情境（第 60 輪規則）
    def shift(d, months, day):
        q = d.year * 12 + d.month - 1 + months
        return D(q // 12, q % 12 + 1, day)

    cf = [r for r in F.get("CFNAIMA3", []) if shift(r[0], 2, 1) <= t]
    def yoy_vs3(rows, avail_m, avail_d):
        """年增率和「3 個月前的年增率」都照日期找；回傳（最新一個兩者都算得出的月份, 年增, 3 個月前年增, 略過的較新月份說明）。"""
        mp = {d: v for d, v in rows}
        pub = [d for d, _ in rows if shift(d, avail_m, avail_d) <= t]
        y = {d: mp[d] / mp[shift(d, -12, 1)] - 1 for d in pub if shift(d, -12, 1) in mp}
        ok = [d for d in sorted(y) if shift(d, -3, 1) in y]
        if not ok:
            return None, None, None, []
        m = ok[-1]; skipped = []
        for d in pub:
            if d > m:
                skipped.append({"month": d.isoformat()[:7], "reason": f"去年同月（{shift(d, -12, 1).isoformat()[:7]}）沒有公布，算不出年增" if shift(d, -12, 1) not in mp else f"3 個月前（{shift(d, -3, 1).isoformat()[:7]}）算不出年增"})
        return m, y[m], y[shift(m, -3, 1)], skipped

    cpi_m, cpi_now, cpi_3m, cpi_skipped = yoy_vs3(F.get("CPILFESL", []), 1, 20)
    pce_m, pce_now, pce_3m, _ = yoy_vs3(F.get("PCEPILFE", []), 2, 1)
    regime = None
    if cf and cpi_m:
        grow = cf[-1][1] > 0; hot = cpi_now > cpi_3m
        name = {(True, False): "金髮女孩", (True, True): "過熱", (False, False): "衰退", (False, True): "停滯性通膨"}[(grow, hot)]
        border = abs(cf[-1][1]) < 0.10 or abs(cpi_now - cpi_3m) < 0.001
        alt = None
        if border:
            other = {(True, False): "金髮女孩", (True, True): "過熱", (False, False): "衰退", (False, True): "停滯性通膨"}
            flips = []
            if abs(cf[-1][1]) < 0.10:
                flips.append(other[(not grow, hot)])
            if abs(cpi_now - cpi_3m) < 0.001:
                flips.append(other[(grow, not hot)])
            alt = flips
        regime = {"label": name, "border": border, "neighbors": alt,
                  "growth": {"series": "CFNAIMA3", "month": cf[-1][0].isoformat()[:7], "value": cf[-1][1], "state": "成長" if grow else "放緩"},
                  "inflation": {"series": "核心 CPI 年增", "month": cpi_m.isoformat()[:7], "value": cpi_now * 100, "threeMonthsAgo": cpi_3m * 100, "state": "升溫" if hot else "降溫", "skipped": cpi_skipped},
                  "pce": None if not pce_m else {"month": pce_m.isoformat()[:7], "value": pce_now * 100, "threeMonthsAgo": pce_3m * 100}}

    # 美股轉折訊號（第 58 輪 A）
    turning = None
    k = last_on_or_before(spx, t, 1)
    if k >= 200 and vix:
        sv = [x[1] for x in spx[:k]]; m50, m200 = sum(sv[-50:]) / 50, sum(sv[-200:]) / 200
        kv = last_on_or_before(vix, t, 1); vv = [x[1] for x in vix[:kv]]
        b20 = change(F.get("BAA10Y", []), last_on_or_before(F.get("BAA10Y", []), t, 2))[0]; d20 = change(F.get("DGS10", []), last_on_or_before(F.get("DGS10", []), t, 2))[0]
        conds = [{"label": "標普 500 站上 50 日線和 200 日線", "on": sv[-1] >= m50 and sv[-1] >= m200, "value": f"{sv[-1]:.2f}（50 日線 {m50:.2f}、200 日線 {m200:.2f}）"},
                 {"label": "VIX 回到 25 以下，而且前 60 天曾經 ≥ 35", "on": None if len(vv) < 61 else vv[-1] <= 25 and max(vv[-61:-1]) >= 35, "value": f"{vv[-1]:.2f}（前 60 天最高 {max(vv[-61:-1]):.2f}）" if len(vv) >= 61 else None},
                 {"label": "信用利差 20 天沒有擴大", "on": None if b20 is None else b20 <= 0, "value": None if b20 is None else f"{b20:+.2f} 個百分點"},
                 {"label": "10 年期殖利率 20 天上升不到 0.25", "on": None if d20 is None else d20 < 0.25, "value": None if d20 is None else f"{d20:+.2f} 個百分點"}]
        turning = {"conditions": conds, "met": sum(1 for c in conds if c["on"]), "total": 4, "active": all(c["on"] for c in conds)}

    stats = load_stats()
    recovery = build_recovery(F, Y, t)
    curve = build_curve(F, t)
    dxy = build_dxy(Y, t)
    return {"version": "market-stage-v1", "generatedAt": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "asOf": t.isoformat(),
            "stage": {"tw": stage_position(tw, vix), "us": stage_position(spx, vix), "note": "照「大叔美股筆記」五階段的定義用數字判定；沒有回測，只描述位置"},
            "checklist": {"items": items, "note": "第 59 輪：勾越多，之後 60 天再跌一成的機率越高；平均報酬沒有跟著變差，是注意程度，不是買賣訊號"},
            "futures": futures, "regime": regime, "turning": turning, "recovery": recovery, "curve": curve, "dxy": dxy, "stats": stats, "errors": data.get("errors", [])}


def build_recovery(F, Y, t):
    """大叔美股筆記 2026-12-31「12 月 FOMC 紀要判讀」的 4 條收復條件（擁有者 2026-12-31「做」）。只描述，沒有回測，不影響任何判斷。"""
    conds = []
    spx = Y.get("^GSPC", []); k = last_on_or_before(spx, t, 1); below, m, d = ma_below(spx, k, 200)
    conds.append({"id": "R1", "label": "標普 500 收復 200 日線", "on": None if below is None else not below,
                  "value": None if m is None else f"{spx[k - 1][1]:,.2f}（200 日線 {m:,.0f}）", "date": d.isoformat() if d else None})
    sox = Y.get("^SOX", []); k = last_on_or_before(sox, t, 1); below, m, d = ma_below(sox, k, 50)
    conds.append({"id": "R2", "label": "費半收復 50 日線", "on": None if below is None else not below,
                  "value": None if m is None else f"{sox[k - 1][1]:,.2f}（50 日線 {m:,.0f}）", "date": d.isoformat() if d else None})
    hy = F.get("BAMLH0A0HYM2", []); k = last_on_or_before(hy, t, 1)
    conds.append({"id": "R3", "label": "高收益債利差跌破 3.5%", "on": None if not k else hy[k - 1][1] < 3.5,
                  "value": None if not k else f"{hy[k - 1][1]:.2f}%", "date": hy[k - 1][0].isoformat() if k else None})
    conds.append({"id": "R4", "label": "CoreWeave CDS 回到 1,000 基點以下", "on": None, "value": "網站沒有公開資料，請看原文", "date": None, "manual": True})
    known = [c for c in conds if c["on"] is not None]
    return {"conditions": conds, "met": sum(1 for c in known if c["on"]), "known": len(known), "total": 4,
            "source": "大叔美股筆記 2026-12-31「12 月 FOMC 紀要判讀」", "note": "照原文 4 條條件用數字判定；沒有回測，不是買賣訊號"}


def build_curve(F, t, days=260):
    """美債殖利率曲線：3 個月、2 年、10 年、30 年與 10 年減 2 年、10 年減 3 個月利差（最近約一年，日資料）。只描述。"""
    ids = ["DGS3MO", "DGS2", "DGS10", "DGS30"]
    maps = {sid: {d: v for d, v in F.get(sid, []) if d <= t} for sid in ids}
    dates = sorted(set(maps["DGS3MO"]) & set(maps["DGS2"]) & set(maps["DGS10"]))[-days:]
    if len(dates) < 20:
        return None
    rows = [{"date": d.isoformat(), "y3m": maps["DGS3MO"][d], "y2": maps["DGS2"][d], "y10": maps["DGS10"][d], "y30": maps["DGS30"].get(d),
             "s10_2": round(maps["DGS10"][d] - maps["DGS2"][d], 2), "s10_3m": round(maps["DGS10"][d] - maps["DGS3MO"][d], 2)} for d in dates]
    last, ago = rows[-1], rows[-21] if len(rows) >= 21 else rows[0]
    return {"rows": rows, "latest": last, "monthAgo": {"date": ago["date"], "s10_2": ago["s10_2"], "s10_3m": ago["s10_3m"]},
            "inverted": {"s10_2": last["s10_2"] < 0, "s10_3m": last["s10_3m"] < 0},
            "note": "利差跌破 0＝倒掛（短天期殖利率高於長天期）。紐約聯準會的衰退模型用 10 年減 3 個月；只描述，沒有回測"}


def build_dxy(Y, t):
    """ICE 美元指數（DXY）每日收盤：同網站美元卡的零軸算法（前 20 筆最高／最低，不含當天）＋近一年最高。
    擁有者 2027-01-01「好」：新聞說美元創新高、網站的 FRED 先進經濟體美元指數一週才公布一次。只當參考，不計分。"""
    rows = [(d, v) for d, v in Y.get("DX-Y.NYB", []) if d <= t]
    if len(rows) < 21:
        return None
    d, v = rows[-1]
    prior = [x for _, x in rows[-21:-1]]
    hi, lo = max(prior), min(prior)
    year = [x for dd, x in rows if dd > d - dt.timedelta(days=365)]
    return {"date": d.isoformat(), "value": round(v, 3), "priorHigh": round(hi, 3), "priorLow": round(lo, 3),
            "axis": round((v - hi) / (hi - lo) * 100, 2) if hi > lo else None, "newHigh20": v > hi,
            "high250": round(max(year), 3), "isHigh250": v >= max(year), "source": "Yahoo DX-Y.NYB（ICE 美元指數）"}


def load_stats():
    out = {}
    try:
        s59 = json.loads((ROOT / "results/backtests/round59/summary.json").read_text())
        out["checklist"] = {p: {b: {"pDd10": r["p_dd10"], "fwd60": r["fwd60"], "days": r["days"]} for b, r in v.items()} for p, v in s59["buckets"].items()}
    except Exception:
        out["checklist"] = None
    try:
        s60 = json.loads((ROOT / "results/backtests/round60/summary.json").read_text())["variants"]["main"]
        out["regime"] = {p: {nm: {"annual": s60[p][nm]["annual"], "pDd10": s60[p][nm]["p_dd10"], "days": s60[p][nm]["days"]} for nm in ("金髮女孩", "過熱", "衰退", "停滯性通膨")} | {"all": s60[p]["all_annual"]} for p in ("2006-2015", "2016-")}
    except Exception:
        out["regime"] = None
    try:
        s58 = json.loads((ROOT / "results/backtests/round58/summary.json").read_text())["A"]["A"]
        ev = s58["events"]
        out["turning"] = {"events": len(ev), "positive250": sum(1 for e in ev if e["r250"] is not None and e["r250"] > 0),
                          "mean120": statistics.fmean(e["r120"] for e in ev if e["r120"] is not None), "lastEvent": ev[-1]["date"] if ev else None}
    except Exception:
        out["turning"] = None
    return out


def main(argv):
    mode = argv[0]
    today = dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).date()
    data = fetch_live(today) if mode == "live" else load_probe(argv[1])
    outp = Path(argv[-1])
    rev_path = ROOT / "results/backtest-data/revenue/revenue.csv.gz"
    revenue = market_revenue_yoy(rev_path) if rev_path.exists() else None
    live_rev = data.get("revenue_live")
    if live_rev and (revenue is None or live_rev["month"] > revenue["month"]):
        revenue = live_rev  # 回測檔只到某個月；有更新的官方彙總就用新的
    result = build(data, revenue, today)
    outp.parent.mkdir(parents=True, exist_ok=True)
    outp.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"tw": result["stage"]["tw"]["label"], "us": result["stage"]["us"]["label"], "count_known": sum(1 for i in result["checklist"]["items"] if i["on"]),
                      "unknown": [i["id"] for i in result["checklist"]["items"] if i["on"] is None], "regime": result["regime"] and result["regime"]["label"],
                      "turning": result["turning"] and result["turning"]["met"], "errors": result["errors"]}, ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv[1:])
