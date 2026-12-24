"""QuantLib synthetic QQQ research replay. Actual input spots, modeled option quotes."""
from pathlib import Path
from statistics import median,mean
from math import log,exp,sqrt,floor
import sys,hashlib,urllib.request
import QuantLib as ql
import duckdb
from walkforward import futures,fit_hmm,fit_garch,signs,decide,Quote,write,ANCHORS,clock
from backtest import load,spot,stats,YEAR
from qqq_0dte import implied_vol

ROOT='https://raw.githubusercontent.com/Darthh/Nasdaq-QQQ-Options-Data/95059fe8614ee53b470f6c9976e67b965b977da5/qqq-options/dubach-eod/'
FILES={'october.parquet':('chains/2025/qqq_options_2025-10.parquet','f1590af3d55f815e2640cd899ddfdb1eb87d2ee93405a52bcbe7d7a78f5f244a'),
       'spot.parquet':('underlying/2025/qqq_underlying_2025-10.parquet','0d7b953fd4ae0b4f0d8b9fea571870b4d6468e79277a5cd7b8a5ed8272bd2ede')}
def calibrate(folder):
    for name,(url,sha) in FILES.items():
        f=folder/name
        if not f.exists():
            data=urllib.request.urlopen(ROOT+url,timeout=60).read()
            if hashlib.sha256(data).hexdigest()!=sha:raise ValueError(name)
            f.write_bytes(data)
        if hashlib.sha256(f.read_bytes()).hexdigest()!=sha:raise ValueError(name)
    rows=duckdb.execute("""select expiration::date-o.date::date as days,upper(left(type,1)),
          case when abs(strike-s.close)<=2 then 'near' else 'outer' end,
          count(*),median(ask-bid) from read_parquet(?) o join read_parquet(?) s using(date)
          where abs(strike-s.close)<=4 and bid>0 and ask>bid and expiration::date-o.date::date in (0,1)
          group by 1,2,3 order by 1,2,3""",[str(folder/'october.parquet'),str(folder/'spot.parquet')]).fetchall()
    return [dict(days=d,side=s,bucket=b,n=n,width=round(w,4)) for d,s,b,n,w in rows]

def width(table,days,side,k,s):
    return table[days,side,'near' if abs(k-s)<=2 else 'outer']

def observations(day,table):
    obs={}
    for m in ANCHORS:
        t=clock(m)
        s=spot(day,t)
        for j in range(-2,3):
            k=round(s)+j
            if k not in day[t]:continue
            mid=float(day[t][k]['entry_ask'])-width(table,1,'C',k,s)/2
            try:obs[m,j]=implied_vol(mid,s,k,360-m)
            except ValueError:pass
    return obs

def surface(past):
    return {(m,j):median([row[m,j] for row in past if (m,j) in row])
            for m in ANCHORS for j in range(-2,3)}

def market(spots,iv,table,days=1,scale=1.,ivscale=1.):
    day={}
    for m,s in spots.items():
        chain={}
        t=(360-m)/YEAR
        for k in range(round(spots[0])-2,round(spots[0])+3):
            v=iv[m,max(-2,min(2,k-round(s)))]*ivscale
            for side,kind in [('C',ql.Option.Call),('P',ql.Option.Put)]:
                fair=ql.blackFormula(kind,k,s*exp(.04*t),v*sqrt(t),exp(-.04*t))
                ticks=max(1,floor(width(table,days,side,k,s)*scale*100+.5000001))
                bid=max(0,round(100*fair-ticks/2))
                ask=max(1,round(100*fair-ticks/2)+ticks)
                chain[side,k]=Quote(side,k,bid/100,ask/100)
        day[m]=s,chain
    return day

def main(folder,out):
    folder.mkdir(parents=True,exist_ok=True)
    out.mkdir(parents=True,exist_ok=True)
    cal=calibrate(folder)
    write(out/'spreads.csv',cal)
    table={(r['days'],r['side'],r['bucket']):r['width'] for r in cal}
    data=load(folder/'grid.csv')
    dates=sorted(data)
    bars=futures(folder,dates)
    obs={d:observations(data[d],table) for d in dates}
    scenarios={'base':(1,1,1),'half_spread':(1,.5,1),'double_spread':(1,2,1),
               'expiry_close':(0,1,1),'iv_minus_10pct':(1,1,.9),'iv_plus_10pct':(1,1,1.1)}
    ledger=[]; profiles=[]; errors=[]
    for i,d in enumerate(dates[20:],20):
        train=dates[i-20:i]
        iv=surface([obs[t] for t in train])
        g=fit_garch([log(spot(data[x],clock(b))/spot(data[x],clock(a)))**2/(b-a)
                     for x in train for a,b in zip(ANCHORS,ANCHORS[1:])])
        params=fit_hmm([signs(bars[x]['NQ'],285) for x in train])
        spots={m:spot(data[d],clock(m)) for m in ANCHORS}
        for m in ANCHORS:
            profiles.append(dict(date=d,time=clock(m),training_end=train[-1],atm_iv=iv[m,0]))
        for scenario,args in scenarios.items():
            day=market(spots,iv,table,*args)
            if scenario=='base':
                for m,(s,chain) in day.items():
                    for (side,k),q in chain.items():
                        if side=='C':
                            a=float(data[d][clock(m)][k]['entry_ask'])
                            errors.append(dict(date=d,time=clock(m),strike=k,actual=a,synthetic=q.ask,
                                               absolute_usd=round(100*abs(q.ask-a),2)))
            row=decide(d,day,bars[d],g,params,None,True,'confirmed')
            ledger.append(dict(scenario=scenario,**row))
    trades=[r for r in ledger if r['status']=='TRADE']
    summary=[]
    for case in scenarios:
        sub=[r for r in trades if r['scenario']==case]
        summary.append(dict(scenario=case,**stats([r['net'] for r in sub])))
    for name,cond in [('calls',lambda r:r['side']=='C'),('puts',lambda r:r['side']=='P'),
                      ('through_Mar9',lambda r:r['date']<='2026-03-09'),('later',lambda r:r['date']>'2026-03-09')]:
        summary.append(dict(scenario=name,**stats([r['net'] for r in trades if r['scenario']=='base' and cond(r)])))
    base=[r for r in trades if r['scenario']=='base']
    cum=peak=0
    for r in base:
        cum=round(cum+r['net'],2)
        peak=max(cum,peak)
        r.update(cumulative=cum,drawdown=round(peak-cum,2))
    for r in ledger:
        r.setdefault('cumulative','')
        r.setdefault('drawdown','')
    for name,items in [('summary',summary),('ledger',ledger),('trades',base),('volatility',profiles),('price_errors',errors)]:
        if items:write(out/(name+'.csv'),items)
    print(summary)
    print('Mean absolute call ask error',mean(r['absolute_usd'] for r in errors))
if __name__=='__main__':
    main(Path(sys.argv[1] if len(sys.argv)>1 else 'data'),Path('simulation'))
