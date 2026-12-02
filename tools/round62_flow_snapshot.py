#!/usr/bin/env python3
"""第 62 輪附表：最近 20 個交易日，外資、投信在各族群的買賣超金額（上市；證交所 T86 股數 × 當天收盤價）。只列數字。
用法：python3 -I tools/round62_flow_snapshot.py <T86 資料夾> <MI_INDEX 資料夾> <TaiwanStockInfo 資料夾>"""
import json,sys,glob
from pathlib import Path
from collections import defaultdict
G='/home/claude/gate-probe/results/url-probe/'
def bodies(pat):
    p=Path(pat);out={}
    for l in (p/'index.jsonl').read_text().splitlines():
        m=json.loads(l);d=m['url'].split('date=')[1][:8]
        out[d]=json.loads((p/f"{m['n']}.body").read_bytes())
    return out
t86=bodies(sys.argv[1]);mi=bodies(sys.argv[2])
info={};cats={}
p=Path(sys.argv[3])
for l in (p/'index.jsonl').read_text().splitlines():
    m=json.loads(l)
    if 'TaiwanStockInfo' in m['url']:
        for r in json.loads((p/f"{m['n']}.body").read_bytes())['data']:
            if r['type']=='twse': cats.setdefault(r['stock_id'],[]).append(r['industry_category'])
for sid,cs in cats.items():
    spec=[c for c in cs if c not in ('電子工業','其他','所有證券')]
    info[sid]=spec[0] if spec else cs[0]
num=lambda s: float(str(s).replace(',','') or 0)
GROUP={'半導體業':'電子：半導體','電腦及週邊設備業':'電子：電腦週邊','電子零組件業':'電子：零組件','光電業':'電子：光電','其他電子業':'電子：其他','電子通路業':'電子：通路','資訊服務業':'電子：資訊服務','通信網路業':'通信網路',
'金融保險':'金融保險','金融業':'金融保險','食品工業':'食品','油電燃氣業':'油電燃氣','ETF':'ETF','電子工業':'電子：未細分'}
fx=defaultdict(float);it=defaultdict(float);tot_f=tot_i=0;miss=0;days=sorted(t86)
etf_top=defaultdict(lambda:[0.0,0.0,''])
for d in days:
    tb=[t for t in mi[d]['tables'] if (t.get('title') or '').find('每日收盤行情')>=0][0]
    close={r[0].strip():num(r[8]) for r in tb['data'] if r[8] not in ('--','')}
    for r in t86[d]['data']:
        sid=r[0].strip();c=close.get(sid)
        if not c: miss+=1;continue
        f=(num(r[4])+num(r[7]))*c/1e8; i=num(r[10])*c/1e8
        cat=info.get(sid)
        if cat is None and sid.startswith('00'): cat='ETF'
        g=GROUP.get(cat,'其他傳產' if cat else '未分類')
        if sid=='2330': g='電子：台積電'
        fx[g]+=f;it[g]+=i;tot_f+=f;tot_i+=i
        if g=='ETF': e=etf_top[sid];e[0]+=f;e[1]+=i;e[2]=r[1].strip()
print(days[0],days[-1],len(days),'missing close rows',miss)
print('外資合計 %.0f 億, 投信合計 %.0f 億'%(tot_f,tot_i))
for g in sorted(fx,key=lambda k:fx[k]): print(f'{g:10s} 外資 {fx[g]:+9.0f}  投信 {it[g]:+7.0f}')
print('ETF 投信+外資 前幾名:')
for sid,(f,i,n) in sorted(etf_top.items(),key=lambda kv:-(kv[1][0]+kv[1][1]))[:6]: print(sid,n,round(f),round(i))
