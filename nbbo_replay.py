"""Replay the frozen two-model 675-session experiment with local Databento CBBO-1m files."""
import csv,sys,time
from collections import defaultdict
from datetime import datetime
from decimal import Decimal
from math import exp,sqrt
from pathlib import Path
from zoneinfo import ZoneInfo
from replay_0dte import Quote,Costs,select,rank,simulate,YEAR
ROOT=Path(__file__).resolve().parent
ET=ZoneInfo('America/New_York')
def read(f):
    with open(f,newline='') as src:yield from csv.DictReader(src)
def save(path,items):
    if not items:return
    with open(path,'w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(items[0]))
        w.writeheader()
        w.writerows(items)
def clock(t):return f'{10+t//60:02}:{t%60:02}'
def parse(f,date):
    import databento as db
    store=db.DBNStore.from_file(f)
    if str(store.schema)!='cbbo-1m' or store.dataset!='OPRA.PILLAR': raise ValueError('Unexpected dataset')
    frame=store.to_df(pretty_ts=False,map_symbols=True)
    book={}
    for row in frame.itertuples():
        sec,nanos=divmod(int(row.Index),10**9)
        dt=datetime.fromtimestamp(sec,ET)
        assert str(dt.date())==date and not dt.second and not nanos
        sym=row.symbol.replace(' ','')
        assert sym.startswith('QQQ'+date.replace('-','')[2:])
        k=int(sym[-8:])/1000
        key=dt.strftime('%H:%M'),sym[-9],k
        if key in book:raise ValueError(key)
        b,a=round(float(row.bid_px_00),4),round(float(row.ask_px_00),4)
        book[key]=(Quote(sym[-9],k,b,a),int(row.bid_sz_00),int(row.ask_sz_00))
    return book
def decision(r,book):
    d,side=r['date'],r['side']
    s,vol=float(r['spot']),float(r['vol'])
    hs=list(map(int,r['horizons'].split()))
    res=dict(date=d,model=r['model'],status='PASS',side=side,spot=s,strike='',planned='',exit='',
             entry_bid='',entry_ask='',ask_size='',exit_bid='',exit_ask='',bid_size='',ev='',net='')
    chain=[]
    for k in range(round(s)-2,round(s)+3):
        rec=book.get(('10:00',side,k))
        if not rec:return dict(res,status='MISSING_ENTRY')
        q,bs,az=rec
        if 0<q.bid<=q.ask<100 and min(bs,az)>0:chain.append(q)
    if not chain:return dict(res,status='NO_TWO_SIDED_ENTRY')
    paths=simulate(s,hs,vol,0,2000,42+int(d.replace('-','')))
    if r['model']=='upgraded':
        drift=(1 if side=='C' else -1)*min(abs(float(r['forecast'])),vol*sqrt(30/YEAR))
        for h in hs:
            f=exp(drift*min(h,30)/30)
            paths[h]=[(p*f,v) for p,v in paths[h]]
    best=select(rank(s,chain,360,paths,Costs()))
    if not best:return res
    q=best.quote
    t=clock(int(r['exits'].split()[hs.index(best.hold)]))
    res.update(strike=q.strike,planned=clock(best.hold),exit=t,entry_bid=q.bid,entry_ask=q.ask,
               ask_size=book['10:00',side,q.strike][2],ev=round(best.net_ev,4))
    ex=book.get((t,side,q.strike))
    if not ex:return dict(res,status='MISSING_EXIT')
    x,bs,_=ex
    res.update(exit_bid=x.bid,exit_ask=x.ask,bid_size=bs)
    if not 0<=x.bid<=x.ask<100:return dict(res,status='INVALID_EXIT')
    if x.bid==0 or bs<=0:return dict(res,status='NO_BID')
    return dict(res,status='CLOSED',net=round((x.bid-q.ask-.02)*100-1.30,2))
def stats(rows):
    peak=dd=cum=w=0
    for r in rows:
        val=round(float(r['net'])*100)
        cum+=val;peak=max(peak,cum);dd=max(dd,peak-cum);w+=val>0
    return dict(trades=len(rows),wins=w,win_pct=round(100*w/len(rows),2) if rows else '',
                net_usd=cum/100,drawdown_usd=dd/100,avg_usd=round(cum/len(rows)/100,2) if rows else '')
def summarize(rows,out):
    results=[];fills=[]
    for model in ('current','upgraded'):
        rr=[r for r in rows if r['model']==model]
        cum=peak=0
        for r in rr:
            if r['status']=='CLOSED':
                cum=round(cum+r['net'],2);peak=max(peak,cum)
                fills.append(dict(r,cumulative=cum,drawdown=round(peak-cum,2)))
        for y in ['all','2023','2024','2025']:
            sample=[r for r in rr if y=='all' or r['date'].startswith(y)]
            ok=[r for r in sample if r['status']=='CLOSED']
            miss=sum(r['status'] not in ('CLOSED','PASS','NO_BID') for r in sample)
            results.append(dict(model=model,period=y,missing=miss,no_bid=sum(r['status']=='NO_BID' for r in sample),**stats(ok)))
    save(out/'decisions.csv',rows);save(out/'trades.csv',fills);save(out/'summary.csv',results)
    print(results)
def run(folder,out,watch=False):
    out.mkdir(exist_ok=True,parents=True)
    byday=defaultdict(list)
    for r in read(ROOT/'signals.csv'):byday[r['date']].append(r)
    assert len(byday)==269
    rows=[];coverage=[]
    for i,d in enumerate(sorted(byday),1):
        path=folder/(d+'.dbn.zst')
        while watch and (not path.exists() or time.time()-path.stat().st_mtime<2):time.sleep(2)
        book=parse(path,d)
        coverage.append(dict(date=d,records=len(book)))
        for r in byday[d]:
            rows.append(decision(r,book))
        if i%25==0:
            print(i,d,flush=True)
            save(out/'checkpoint.csv',rows)
    save(out/'coverage.csv',coverage)
    summarize(rows,out)
if __name__=='__main__':run(Path(sys.argv[1]),Path(sys.argv[2]),'--watch' in sys.argv)
