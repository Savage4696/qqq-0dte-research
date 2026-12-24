"""Paired synthetic QQQ replay. See README.md."""
from pathlib import Path
from math import sqrt,log
from statistics import mean,stdev
import csv,sys,hashlib,urllib.request
import duckdb
from synthetic import market,surface,ANCHORS
from walkforward import write,fit_hmm,fit_garch,signs,hmm,signal,decide,clock
from backtest import stats,pnl,C
from replay_0dte import rank,select,simulate
from qqq_0dte import implied_vol,YEAR

def fetch(folder):
    folder.mkdir(exist_ok=True,parents=True)
    with Path(__file__).with_name('sources.csv').open() as f:
        for row in csv.DictReader(f):
            p=folder/row['name']
            if not p.exists():
                import shutil
                with urllib.request.urlopen(row['url'],timeout=240) as r,p.open('wb') as sink:
                    shutil.copyfileobj(r,sink)
            if hashlib.sha256(p.read_bytes()).hexdigest()!=row['sha256']:
                raise ValueError(f'Source mismatch: {p}')

def inputs(folder,out):
    fetch(folder)
    conn=duckdb.connect()
    conn.execute("set threads=3")
    spreads=conn.execute("""select upper(left(type,1)),case when abs(strike-s.close)<=2 then 'near' else 'outer' end,
           count(*),median(ask-bid) from read_parquet(?) o join read_parquet(?) s using(date)
           where abs(strike-s.close)<=4 and bid>0 and ask>bid and expiration::date-o.date::date=1
           group by 1,2 order by 1,2""",[str(folder/'oct22.parquet'),str(folder/'spot22.parquet')]).fetchall()
    write(out/'spreads.csv',[dict(side=t,bucket=b,n=n,width=round(w,4)) for t,b,n,w in spreads])
    table={(1,t,b):round(w,4) for t,b,n,w in spreads}
    frames={}
    for symbol in ('QQQ','NQ','ES'):
        frame={}
        sql="""with bars as (select ts at time zone 'America/New_York' t,open,close from read_parquet(?)
        where ts>='2022-11-01 00:00:00+00' and ts<'2025-10-01 00:00:00+00' and volume>0)
        select t::date,hour(t)*60+minute(t)-600 m,open,close from bars where m between -30 and 284"""
        for d,m,o,c in conn.execute(sql,[str(folder/(symbol+'.parquet'))]).fetchall():
            rows=frame.setdefault(str(d),{})
            if m in rows or min(o,c)<=0:raise ValueError((symbol,d,m))
            rows[m]=(o,c)
        frames[symbol]=frame
    days=set()
    ivs={}
    for yr in range(2022,2026):
        sql="""with bars as (select ts at time zone 'America/New_York' t,* from read_parquet(?)
          where expiry between '2022-11-01' and '2025-09-30' and volume>0 and close>0)
          select expiry,hour(t)*60+minute(t)-599 m,strike,close from bars
          where expiry=t::date and m in (0,60,120,180,240,285) and "right"='C'"""
        for date,m,k,p in conn.execute(sql,[str(folder/f'{yr}.parquet')]).fetchall():
            d=str(date)
            days.add(d)
            if m-1 not in frames['QQQ'].get(d,{}):continue
            s=frames['QQQ'][d][m-1][1]
            j=k-round(s)
            if abs(j)>2 or j!=int(j):continue
            try:v=implied_vol(p,s,k,360-m)
            except ValueError:continue
            ivs.setdefault(d,{})[m,int(j)]=v
    conn.close()
    sessions={};audit=[]
    for d in sorted(frames['QQQ']):
        counts={s:len(f.get(d,{})) for s,f in frames.items()}
        reason='no 0DTE' if d not in days else 'short or incomplete' if min(counts.values())<315 else 'eligible'
        audit.append(dict(date=d,**counts,iv_count=len(ivs.get(d,{})),status=reason))
        if reason!='eligible':continue
        bars={s:v[d] for s,v in frames.items()}
        spots={m:bars['QQQ'][m-1][1] for m in range(286)}
        sessions[d]=(bars,spots,ivs.get(d,{}))
    write(out/'coverage.csv',audit)
    return sessions,table

def features(bars):
    nq,es=signal(bars,0)
    q=bars['QQQ']
    return [nq,es,q[-1][1]/q[-30][0]-1,q[-1][1]/q[-5][0]-1,
            sqrt(sum(log(q[i][1]/q[i][0])**2 for i in range(-30,0)))]

def predict(training,x):
    # 30-minute QQQ log-return ridge regression. Unpenalized intercept.
    columns=list(zip(*(f for f,y in training)))
    mu=[mean(col) for col in columns]
    sd=[max(stdev(col),1e-10) for col in columns]
    def standard(f):return [(a-b)/c for a,b,c in zip(f,mu,sd)]
    z=[standard(f) for f,y in training]
    y=[r for f,r in training]; y0=mean(y)
    n=len(x)
    a=[[sum(row[j]*row[k] for row in z)+(20 if j==k else 0) for k in range(n)]
       +[sum(row[j]*(v-y0) for row,v in zip(z,y))] for j in range(n)]
    for j in range(n):
        a[j]=[v/a[j][j] for v in a[j]]
        for k in range(n):
            if k!=j:a[k]=[v-a[k][j]*u for v,u in zip(a[k],a[j])]
    return y0+sum(b*row[-1] for b,row in zip(standard(x),a))

def stopping(spots,bars,side,vol,horizon):
    sign=1 if side=='C' else -1
    trail=vol*sqrt(30/YEAR)
    best=0.
    for m in range(1,horizon):
        gain=sign*log(spots[m]/spots[0])
        best=max(best,gain)
        if best-gain>=trail:return m,'trailing_stop'
        if m>=10 and m%5==0 and all(sign*(bars[t][m-1][1]-bars[t][m-10][0])<0 for t in ('NQ','ES')):
            return m,'reversal'
    return horizon,'scheduled'

def alt(d,day,bars,spots,g,states,forecast,iv,table):
    nq,es=signal(bars,0)
    direction='C' if min(nq,es)>0 else 'P' if max(nq,es)<0 else ''
    vol=sqrt(g[3]*YEAR)
    res=dict(date=d,model='upgraded',vol=vol,trend='',nq=nq,es=es,status='PASS',side='',
             strike='',planned='',exit='',reason='direction',ask='',bid='',net=0,forecast=forecast)
    if not direction:return res
    sign=1 if direction=='C' else -1
    prob=hmm(signs(bars['NQ'],0),*states[direction])[0]
    res['trend']=prob
    if prob<=.5:return dict(res,reason='regime')
    if sign*forecast<=0:return dict(res,reason='forecast')
    s=spots[0]
    horizons=[5,15,30,60,90]
    # Cap the forecast at one 30-minute sigma and apply only for the first 30 minutes.
    drift=sign*min(abs(forecast),vol*sqrt(30/YEAR))
    from math import exp
    paths=simulate(s,horizons,vol,0,2000,42+int(d.replace('-','')))
    for h in horizons:
        factor=exp(drift*min(h,30)/30)
        paths[h]=[(p*factor,v) for p,v in paths[h]]
    choice=select(rank(s,[q for q in day[0][1].values() if q.side==direction],360,paths,C))
    if not choice:return dict(res,reason='EV')
    q=choice.quote
    m,why=stopping(spots,bars,direction,vol,choice.hold)
    lo=max(t for t in ANCHORS if t<=m)
    hi=min(t for t in ANCHORS if t>m)
    interp=dict(iv)
    for j in range(-2,3):
        interp[m,j]=iv[lo,j]+(iv[hi,j]-iv[lo,j])*(m-lo)/(hi-lo)
    bid=market({0:s,m:spots[m]},interp,table)[m][1][direction,q.strike].bid
    return dict(res,status='TRADE',side=direction,strike=q.strike,planned=clock(choice.hold),
                exit=clock(m),reason=why,ask=q.ask,bid=bid,net=pnl(q.ask,bid))

def evaluate(task):
    d,bars,spots,train,table=task
    prior=train[-20:]
    iv=surface([r['iv'] for r in prior])
    g=fit_garch([x for r in prior for x in r['sq']])
    h=fit_hmm([r['seq'] for r in prior])
    states={side:fit_hmm([r['seq'] for r in train if r['side']==side]) for side in ('C','P')}
    forecast=predict([(r['x'],r['y']) for r in train],features(bars))
    day=market({m:spots[m] for m in ANCHORS},iv,table)
    base=decide(d,day,bars,g,h,None,True,'confirmed')
    base.update(model='current',forecast='')
    new=alt(d,day,bars,spots,g,states,forecast,iv,table)
    for row in (base,new):
        row.update(train_start=train[0]['date'],train_end=train[-1]['date'])
    return base,new

def tasks(sessions,table):
    train=[]
    for d,(bars,spots,iv) in sessions.items():
        if len(train)>=40:
            yield d,bars,spots,train[-40:],table
        x=features(bars)
        train.append(dict(date=d,iv=iv,seq=signs(bars['NQ'],285),x=x,y=log(spots[30]/spots[0]),
                     side='C' if x[0]>=0 else 'P',
                     sq=[log(spots[b]/spots[a])**2/(b-a) for a,b in zip(ANCHORS,ANCHORS[1:])]))

def summarize(rows,out):
    summary=[]
    for model in ('current','upgraded'):
        part=[r for r in rows if r['model']==model]
        cum=peak=0
        for r in part:
            cum=round(cum+r['net'],2)
            peak=max(cum,peak)
            r.update(cumulative=cum,drawdown=round(peak-cum,2))
        for period in ('all','2023','2024','2025'):
            sample=[r for r in part if period=='all' or r['date'].startswith(period)]
            if sample:
                summary.append(dict(model=model,period=period,sessions=len(sample),
                         **stats([r['net'] for r in sample if r['status']=='TRADE'])))
    write(out/'decisions.csv',rows)
    write(out/'trades.csv',[r for r in rows if r['status']=='TRADE'])
    write(out/'comparison.csv',summary)
    print(summary)

def run(folder,out):
    from concurrent.futures import ProcessPoolExecutor
    out.mkdir(exist_ok=True,parents=True)
    sessions,table=inputs(folder,out)
    rows=[]
    with ProcessPoolExecutor(max_workers=3) as pool:
        for pair in pool.map(evaluate,tasks(sessions,table),chunksize=4):
            rows.extend(pair)
            if len(rows)%300==0:print(len(rows)//2,'sessions paired',flush=True)
    summarize(rows,out)
if __name__=='__main__':
    run(Path(sys.argv[1] if len(sys.argv)>1 else 'data'),Path('multiyear_results'))
