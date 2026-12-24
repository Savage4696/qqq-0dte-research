"""Replay the pinned public QQQ calls grid. Python 3.9+. See BACKTEST.md."""
import csv, hashlib, sys, urllib.request
from pathlib import Path
from collections import defaultdict
from statistics import stdev,mean
from math import log,sqrt
from replay_0dte import rank,select,Quote,Costs,simulate,YEAR

URL='https://raw.githubusercontent.com/aymanokoji/0DTE_QQQ_OPTIONS/2a5d255c089860a6d84d61fe4acc3713e2dccc25/data/0dte_real_opra_v6_grid.csv'
DIGEST='55b101b99e23d1f9cde90efdb0c4c5aa04f6c3aba32a01007e8e76040dbd924b'
OUT=Path(__file__).resolve().parent/'historical'
TIMES={60:'11:00',120:'12:00',180:'13:00',240:'14:00',285:'14:45'}
C=Costs()
def load(file):
    if not file.exists():
        data=urllib.request.urlopen(URL,timeout=60).read()
        if hashlib.sha256(data).hexdigest()!=DIGEST: raise ValueError('Source changed')
        file.write_bytes(data)
    if hashlib.sha256(file.read_bytes()).hexdigest()!=DIGEST: raise ValueError('Unexpected archive')
    days=defaultdict(lambda:defaultdict(dict))
    with file.open() as f:
        for row in csv.DictReader(f):
            days[row['date']][row['entry_hour']][float(row['strike'])]=row
    return {d:days[d] for d in sorted(days) if d not in ('2025-11-28','2025-12-24')}
def spot(day,t):
    values={float(r['qqq_entry']) for r in day[t].values()}
    if len(values)!=1: raise ValueError(t)
    return values.pop()
def save(name,rows):
    with (OUT/(name+'.csv')).open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
def stats(pnls):
    cum=peak=dd=0
    for x in pnls:
        cum=round(cum+x,2)
        peak=max(cum,peak)
        dd=max(dd,peak-cum)
    wins=sum(p>0 for p in pnls)
    return dict(trades=len(pnls),wins=wins,win_pct=round(100*wins/len(pnls),2) if pnls else '',
                net_usd=cum,avg_usd=round(mean(pnls),2) if pnls else '',max_dd_usd=round(dd,2))
def pnl(ask,bid):
    return round(100*(max(0,bid-C.slip)-ask-C.slip)-C.fees,2)
def run(days,spread,seed=42):
    hist=[]; trades=[]; fixed=defaultdict(list); decisions=[]
    for d,day in days.items():
        s=spot(day,'10:00')
        if len(hist)>=20:
            vol=stdev(hist[-20:])*sqrt(YEAR/285)
            paths=simulate(s,TIMES,vol,0,2000,seed+int(d.replace('-','')))
            atm=round(s)
            chain=[]
            for k in range(atm-2,atm+3):
                ask=float(day['10:00'][k]['entry_ask'])
                chain.append(Quote('C',k,round(ask-spread,4),ask))
            ranked=rank(s,chain,360,paths,C)
            choice=select(ranked)
            decisions.append(dict(date=d,spot=s,vol=vol,candidates=len(ranked),
                                  best_ev=round(ranked[0].net_ev,4),status='TRADE' if choice else 'PASS'))
            # Access later observations only after the selection is locked.
            if choice:
                k=choice.quote.strike
                ask=choice.quote.ask
                t=TIMES[choice.hold]
                later=float(day[t][k]['entry_ask'])
                final=float(day['10:00'][k]['exit_bid'])
                bid=max(0,round(later-spread,2))
                trades.append(dict(date=d,entry='10:00',spot=s,strike=k,offset=k-atm,exit=t,
                    hold=choice.hold,entry_ask=ask,iv=round(choice.iv,5),ev=round(choice.net_ev,2),
                    later_ask=later,estimated_bid=bid,net=pnl(ask,bid),final_bid=final,
                    final_net=pnl(ask,final)))
            if spread==.04:
                for q in chain:
                    for t in list(TIMES.values())+['final_bid']:
                        bid=(float(day['10:00'][q.strike]['exit_bid']) if t=='final_bid'
                             else max(0,float(day[t][q.strike]['entry_ask'])-spread))
                        fixed[q.strike-atm,t].append(pnl(q.ask,bid))
        hist.append(log(spot(day,'14:45')/s))
    if spread==.04 and seed==42:
        save('decisions',decisions)
        cum=peak=0
        for row in trades:
            cum=round(cum+row['net'],2)
            peak=max(peak,cum)
            row.update(cumulative=cum,drawdown=round(peak-cum,2))
        save('trades',trades)
        save('fixed',sorted([dict(offset=k,exit=t,**stats(ps)) for (k,t),ps in fixed.items()],
                            key=lambda x:-x['net_usd']))
        save('groups',[dict(group=col,value=v,**stats([x['net'] for x in trades if x[col]==v]))
            for col in ('offset','exit') for v in sorted(set(x[col] for x in trades))])
    return [dict(spread=spread,seed=seed,exit_type=key,**stats([x[key] for x in trades]))
            for key in ('net','final_net')]
if __name__=='__main__':
    OUT.mkdir(exist_ok=True)
    days=load(Path(sys.argv[1] if len(sys.argv)>1 else 'grid.csv'))
    summary=[]
    for spread,seed in [(.04,42),(.02,42),(.08,42),(.04,99)]:
        summary.extend(run(days,spread,seed))
        print(summary[-2:],flush=True)
    save('summary',summary)
