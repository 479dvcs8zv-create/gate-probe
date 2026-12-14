# 第 75 輪事後補做（看過結果後才寫，不下結論）：13 週前改用日期最接近 91 天前（±10 天）的那份報告。
import csv,bisect,datetime as dt,statistics,json,sys
sys.path.insert(0,'tools')
from round75_fed_eps_backtest import load_taiex,Mkt,summ,episodes
D=dt.date
fe='results/backtest-data/fed-eps-49112096555'
spx=Mkt({D.fromisoformat(r['date']):float(r['close']) for r in csv.DictReader(open(fe+'/spx.csv'))})
twx=Mkt(load_taiex('results/backtest-data/twse-cache'))
rep=[]
for r in csv.DictReader(open(fe+'/factset_pe.csv')):
    if not r['forward_pe']: continue
    rd=D.fromisoformat(r['report_date']); k=bisect.bisect_left(spx.d,rd)-1
    rep.append((rd,spx.c[k]/float(r['forward_pe'])))
dates=[x[0] for x in rep]
def chg(i):
    tgt=rep[i][0]-dt.timedelta(days=91); j=bisect.bisect_left(dates,tgt)
    c=[k for k in (j-1,j) if 0<=k<i and abs((dates[k]-tgt).days)<=10]
    if not c: return None
    k=min(c,key=lambda k:abs((dates[k]-tgt).days)); return rep[i][1]/rep[k][1]-1
out={}
for p,(lo,hi) in (("2017-2021",(D(2017,1,1),D(2021,12,31))),("2022-",(D(2022,1,1),D(2100,1,1)))):
    idx=[i for i in range(len(rep)) if lo<=dates[i]<=hi and chg(i) is not None]
    a=[i for i in idx if chg(i)<=-0.01]; b=[i for i in idx if chg(i)>-0.01]
    out[p]={"下修週":len(a),"段數":episodes([chg(i)<=-0.01 for i in idx]),"其他週":len(b)}
    for mn,m in (("美股",spx),("台股",twx)):
        out[p][mn]={"下修週":summ([m.fwd_after(dates[i],60) for i in a]),"其他週":summ([m.fwd_after(dates[i],60) for i in b])}
print(json.dumps(out,ensure_ascii=False,indent=1))
json.dump(out,open('results/backtests/round75/post_hoc_date_lookup.json','w'),ensure_ascii=False,indent=1)
