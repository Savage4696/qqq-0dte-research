"""Matched walk-forward QQQ replay. See UPGRADE.md for conventions."""
import argparse, csv, gzip, hashlib, urllib.request
from math import sqrt, log, isfinite
from statistics import mean, stdev
from pathlib import Path
from backtest import load, spot, TIMES, stats, pnl, YEAR, C
from replay_0dte import Quote, rank, select, simulate, snapshots

BASE='https://raw.githubusercontent.com/kfccolonel1/BARS/b8f2d8ab36e44c289036ce093bf7c9f04073a7d9/'
FILES={'ES.csv':('ES/1min/ES_1min_2025-06-20_2026-10-09_stitched.csv','36baf1581b5a7ea2533812c101b7057cc6166162e14e089cb699650fd5c7635d'),
       'NQ.csv.gz':('NQ/1min/NQ_1min_continuous.csv.gz','77641a522d8aed138505b947e9d7d1d5020bd99ee08688e963a0894812514e66')}
ANCHORS=[0,*TIMES]
def clock(m):
    return f'{10+m//60:02}:{m%60:02}'

def futures(folder,dates):
    data={d:{} for d in dates}
    for name,(url,digest) in FILES.items():
        path=folder/name
        if not path.exists():
            raw=urllib.request.urlopen(BASE+url,timeout=90).read()
            if hashlib.sha256(raw).hexdigest()!=digest: raise ValueError('Data hash mismatch')
            path.write_bytes(raw)
        if hashlib.sha256(path.read_bytes()).hexdigest()!=digest: raise ValueError(name)
        with (gzip.open if name.endswith('gz') else open)(path,'rt') as f:
            for line in f:
                if line[:10] not in data or not '09:30'<=line[11:16]<'14:45': continue
                ts,o,_,_,c,*_=line.split(',')
                m=int(ts[11:13])*60+int(ts[14:16])-600
                data[ts[:10]].setdefault(name[:2],{})[m]=(float(o),float(c))
    for d,row in data.items():
        for symbol in ('NQ','ES'):
            if len(row.get(symbol,{}))!=315: raise ValueError(f'Incomplete {symbol} on {d}')
    return data

def sparse(folder,spread):
    data={}
    for d,day in load(folder/'grid.csv').items():
        k=round(spot(day,'10:00'))
        data[d]={}
        for m in ANCHORS:
            t=clock(m)
            chain={}
            for strike in range(k-2,k+3):
                a=float(day[t][strike]['entry_ask'])
                chain['C',strike]=Quote('C',strike,max(0,round(a-spread,4)),a)
            data[d][m]=spot(day,t),chain
    return data

def minutes(file):
    data={}
    with open(file,newline='') as f:
        for t,s,end,_,_,chain in snapshots(csv.DictReader(f)):
            m=t.hour*60+t.minute-600
            if 0<=m<=285 and (end.hour,end.minute)==(16,0):
                data.setdefault(t.date().isoformat(),{})[m]=s,chain
    for d,day in data.items():
        if set(day)!=set(range(286)): raise ValueError(f'Missing QQQ minutes on {d}')
        atm=round(day[0][0])
        for m,(_,chain) in day.items():
            for k in range(atm-2,atm+3):
                for side in ('C','P'):
                    q=chain.get((side,k))
                    if not q or not 0<=q.bid<=q.ask or not isfinite(q.ask):
                        raise ValueError(f'Invalid quote {d} {clock(m)} {side}{k}')
    return data

def fit_garch(squares):
    # Variance-targeted Gaussian QMLE. Squares are log return squared per minute.
    level=max(1e-14,mean(squares))
    def score(a,b):
        v=level
        loss=0.
        w=level*(1-a-b)
        for x in squares:
            loss+=log(v)+x/v
            v=w+a*x+b*v
        return loss,(w,a,b,v)
    return min(score(a,b) for a in (.025,.05,.1,.15,.2,.3)
               for b in (.3,.5,.65,.75,.85,.9,.95) if a+b<.995)[1]

def update(g,x):
    w,a,b,v=g
    return w,a,b,w+a*x+b*v

def signs(nq,m):
    changes=[nq[i+4][1]-nq[i][0] for i in range(-30,m-4,5)]
    return [a*b>0 for a,b in zip(changes,changes[1:]) if a*b!=0]

def hmm(obs,stay,emit):
    # Hidden states trend and reversal. Observation is a repeated five-minute sign.
    p=.5
    ll=0.
    for repeated in obs:
        p=p*stay+(1-p)*(1-stay)
        likelihood=emit if repeated else 1-emit
        z=p*likelihood+(1-p)*(1-likelihood)
        p=p*likelihood/z
        ll+=log(z)
    return p,ll

def fit_hmm(seq):
    return max(((s,e) for s in (.65,.8,.9,.97) for e in (.55,.65,.75,.85)),
               key=lambda par:sum(hmm(x,*par)[1] for x in seq))

def signal(f,m):
    return [f[s][m-1][1]/f[s][m-30][0]-1 for s in ('NQ','ES')]

def decide(d,day,f,g,params,baseline,full,mode):
    seed=42+int(d.replace('-',''))
    s,chain=day[0]
    nq,es=signal(f,0)
    trend=hmm(signs(f['NQ'],0),*params)[0]
    direction='C' if nq>0 and es>0 else 'P' if nq<0 and es<0 else ''
    vol=baseline if mode=='original' else sqrt(YEAR*g[3])
    result=dict(date=d,model=mode,vol=vol,trend=trend,nq=nq,es=es,status='PASS',
                side='',strike='',planned='',exit='',reason='',ask='',bid='',net=0)
    filtered=mode in ('confirmed','adaptive')
    if filtered and (not direction or (direction=='P' and not full)):
        return dict(result,reason='direction')
    if filtered and trend<=.5: return dict(result,reason='regime')
    grid=sorted(set(TIMES)|({5,15,30} if full and mode=='adaptive' else set()))
    choices=[q for q in chain.values() if abs(q.strike-round(s))<=2 and
             (not filtered or q.side==direction)]
    paths=simulate(s,grid,vol,0,2000,seed)
    best=select(rank(s,choices,360,paths,C))
    if not best: return dict(result,reason='EV')
    q=best.quote
    target=best.hold
    prev=0
    reason='scheduled'
    for m in (range(5,286,5) if full else TIMES):
        if m>=target: break
        if mode!='adaptive':continue
        price,quotes=day[m]
        current=quotes[q.side,q.strike]
        g=update(g,log(price/day[prev][0])**2/(m-prev))
        prev=m
        if not all(x*(1 if q.side=='C' else -1)>0 for x in signal(f,m)):
            reason='confirmation lost'
            target=m
            break
        if hmm(signs(f['NQ'],m),*params)[0]<=.5:
            reason='regime changed'
            target=m
            break
        holds=sorted({h-m for h in grid if h>m}|({h for h in (5,15,30) if h+m<=285} if full else set()))
        scenarios=simulate(price,holds,sqrt(g[3]*YEAR),0,2000,seed+m)
        ranks=rank(price,[current],360-m,scenarios,C)
        # Undo hypothetical fresh entry and compare future proceeds to liquidation now.
        now=max(0,current.bid-C.slip)
        if not ranks or ranks[0].net_ev+100*(current.ask+C.slip-now)+C.fees<=0:
            reason='liquidate'
            target=m
            break
        target=m+ranks[0].hold
    bid=day[target][1][q.side,q.strike].bid
    return dict(result,status='TRADE',side=q.side,strike=q.strike,planned=clock(best.hold),
                exit=clock(target),reason=reason,ask=q.ask,bid=bid,net=pnl(q.ask,bid))

def write(file,rows):
    with open(file,'w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

def run(data,bars,out,full=False):
    if len(data)<=20: raise ValueError('Need at least 21 matched sessions')
    out.mkdir(exist_ok=True,parents=True)
    dates=sorted(data)
    rows=[]
    params=[]
    steps=list(range(0,286,5)) if full else ANCHORS
    for i,d in enumerate(dates[20:],20):
        train=dates[i-20:i]
        past=[data[x] for x in train]
        base=stdev(log(day[285][0]/day[0][0]) for day in past)*sqrt(YEAR/285)
        g=fit_garch([log(day[j][0]/day[k][0])**2/(j-k)
                     for day in past for k,j in zip(steps,steps[1:])])
        h=fit_hmm([signs(bars[x]['NQ'],285) for x in train])
        params.append(dict(date=d,start=train[0],end=train[-1],omega=g[0],alpha=g[1],
                           beta=g[2],stay=h[0],emit=h[1]))
        for mode in ('original','garch','confirmed','adaptive'):
            rows.append(decide(d,data[d],bars[d],g,h,base,full,mode))
    write(out/'ledger.csv',rows)
    write(out/'fits.csv',params)
    summary=[]
    for end in sorted({dates[-1]}|({'2026-03-09'} if not full else set())):
        for mode in ('original','garch','confirmed','adaptive'):
            sub=[r for r in rows if r['model']==mode and r['date']<=end]
            summary.append(dict(through=end,model=mode,days=len(sub),
                           **stats([r['net'] for r in sub if r['status']=='TRADE'])))
            print(summary[-1],flush=True)
    write(out/'comparison.csv',summary)

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--data',type=Path,default=Path('data'))
    p.add_argument('--minutes',type=Path)
    p.add_argument('--out',type=Path,default=Path('comparison'))
    p.add_argument('--spread',type=float,default=.04)
    a=p.parse_args()
    a.data.mkdir(exist_ok=True,parents=True)
    data=minutes(a.minutes) if a.minutes else sparse(a.data,a.spread)
    run(data,futures(a.data,data),a.out,bool(a.minutes))
