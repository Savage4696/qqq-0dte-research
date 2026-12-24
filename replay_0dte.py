"""Offline single-contract QQQ replay. See README.md for input and assumptions."""
import argparse
import csv
from dataclasses import dataclass
from datetime import datetime, timedelta, date
from itertools import groupby
from math import exp, isfinite, log, sqrt, fsum
from statistics import stdev
from zoneinfo import ZoneInfo
from qqq_0dte import YEAR, call, implied_vol
from monte_carlo import simulate

ET = ZoneInfo("America/New_York")
MIN = timedelta(minutes=1)

@dataclass(frozen=True)
class Costs:
    fees: float = 1.30       # dollars per round trip
    slip: float = .01        # dollars/share each side
    spread_factor: float = 1.0
    def __post_init__(self):
        if not all(isfinite(x) and x>=0 for x in vars(self).values()):
            raise ValueError("Costs must be finite and nonnegative")

@dataclass(frozen=True)
class Quote:
    side: str
    strike: float
    bid: float
    ask: float

@dataclass(frozen=True)
class Candidate:
    quote: Quote
    hold: int
    iv: float
    net_ev: float
    pop: float

def rank(spot, chain, minutes_left, paths, costs, rate=.04, yield_rate=0.):
    """Current valid same-day chain and equal-weight scenarios only. Best first."""
    if not all(map(isfinite,(spot,minutes_left,rate,yield_rate))) or min(spot,minutes_left)<=0:
        raise ValueError("Invalid market inputs")
    for h, samples in paths.items():
        if not 0<h<minutes_left or len(samples)==0:
            raise ValueError("Require nonempty scenarios strictly before expiry")
        if any(not (isfinite(s) and s>0 and isfinite(d)) for s,d in samples):
            raise ValueError("Invalid scenario")
    ranked=[]
    for q in chain:
        k=q.strike
        if (q.side not in ('C','P') or not 0<q.bid<=q.ask or k<=0 or
            not all(map(isfinite,(k,q.bid,q.ask)))):
            continue
        # European put P(S,K,r,q) equals call C(K,S,q,r).
        put=q.side=='P'
        a,b,r,y=(k,spot,yield_rate,rate) if put else (spot,k,rate,yield_rate)
        try:
            iv=implied_vol((q.bid+q.ask)/2,a,b,minutes_left,r,y)
        except ValueError:
            continue
        debit=100*(q.ask+costs.slip)+costs.fees
        haircut=(q.ask-q.bid)*costs.spread_factor/2+costs.slip
        for h,samples in paths.items():
            t=minutes_left-h
            pnls=[]
            for s,change in samples:
                if iv+change<=0:
                    raise ValueError("Scenario produces nonpositive IV")
                v=call(k,s,t,iv+change,r,y) if put else call(s,k,t,iv+change,r,y)
                pnls.append(100*max(0.,v-haircut)-debit)
            ranked.append(Candidate(q,h,iv,fsum(pnls)/len(pnls),
                                    sum(x>0 for x in pnls)/len(pnls)))
    return sorted(ranked,key=lambda c:(-c.net_ev,c.hold,c.quote.side,c.quote.strike))

def select(ranked, min_ev=0.):
    if not isfinite(min_ev) or min_ev<0:
        raise ValueError("Invalid net EV threshold")
    return ranked[0] if ranked and ranked[0].net_ev>min_ev else None

def timestamp(raw):
    t=datetime.fromisoformat(raw)
    if t.tzinfo is None or t.second or t.microsecond:
        raise ValueError("Use offset-aware minute timestamps")
    return t.astimezone(ET)

def snapshots(rows):
    previous=None
    for now,group in groupby(rows,lambda row:timestamp(row['time'])):
        if previous and now<=previous:
            raise ValueError("Input must be sorted by timestamp")
        previous=now
        chain={}
        meta=None
        for row in group:
            if row['symbol']!='QQQ' or date.fromisoformat(row['expiry'])!=now.date():
                continue
            close=timestamp(row['close'])
            spot=float(row['spot'])
            if close.date()!=now.date() or not isfinite(spot) or spot<=0:
                raise ValueError("Bad close or spot")
            data=(spot,close,float(row.get('vol') or 0),float(row.get('drift') or 0))
            if meta and data!=meta:
                raise ValueError("Inconsistent snapshot metadata")
            meta=data
            q=Quote(row['side'],float(row['strike']),float(row['bid']),float(row['ask']))
            key=(q.side,q.strike)
            if key in chain:
                raise ValueError("Duplicate contract")
            chain[key]=q
        if meta:
            yield now,*meta,chain

def replay(rows, horizons=(5,15,30,60), costs=Costs(), n=2000, seed=42,
           min_ev=0., buffer=5, rate=.04, yield_rate=0., forecast=simulate, audit=None):
    """Stream one position at a time. Missing exits halt that day's replay."""
    if buffer<1 or not horizons or any(h<=0 for h in horizons):
        raise ValueError("Use positive horizons and at least a one-minute buffer")
    day=position=last=None
    for now,spot,close,vol,drift,chain in snapshots(rows):
        if now.date()!=day:
            if position:
                yield dict(position,status='MISSING_EXIT')
            day,position,last,returns,halt,session_close=now.date(),None,None,[],False,close
        if close!=session_close:
            raise ValueError("Session close changed within a day")
        if halt:
            continue
        if last and now-last[0]==MIN:
            returns=(returns+[log(spot/last[1])])[-30:]
        else:
            returns=[]
        last=now,spot
        if position:
            if now<position['exit']:
                continue
            q=chain.get((position['side'],position['strike']))
            if now!=position['exit'] or not q or not 0<q.bid<=q.ask or not isfinite(q.ask):
                yield dict(position,status='MISSING_EXIT')
                halt=True
            else:
                pnl=100*(max(0,q.bid-costs.slip)-position['ask']-costs.slip)-costs.fees
                yield dict(position,status='CLOSED',exit_bid=q.bid,realized=round(pnl,6))
            position=None
            continue
        left=(close-now)//MIN
        allowed=[h for h in horizons if h<=left-buffer]
        if not allowed:
            continue
        if vol==0:
            if len(returns)<30 or stdev(returns)==0:
                yield dict(entry=now,status='WARMUP')
                continue
            vol=stdev(returns)*sqrt(YEAR)
        paths=forecast(spot,allowed,vol,drift,n,seed+int(now.timestamp()/60))
        if set(paths)!=set(allowed):
            raise ValueError("Forecast horizons do not match request")
        ranked=rank(spot,chain.values(),left,paths,costs,rate,yield_rate)
        if audit is not None:
            for i,item in enumerate(ranked,1):
                audit.writerow([now,i,item.quote.side,item.quote.strike,item.quote.ask,
                                now+item.hold*MIN,item.iv,item.net_ev,item.pop])
        if not ranked:
            yield dict(entry=now,status='NO_VALID_QUOTES')
            continue
        c=ranked[0]
        record=dict(entry=now,exit=now+c.hold*MIN,side=c.quote.side,strike=c.quote.strike,
                    ask=c.quote.ask,iv=c.iv,net_ev=c.net_ev,pop=c.pop,candidates=len(ranked))
        if select(ranked,min_ev):
            position=record
        else:
            yield dict(record,status='NO_TRADE')
    if position:
        yield dict(position,status='MISSING_EXIT')

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('csv_file')
    p.add_argument('--audit',help='Optional CSV of all ranked candidates')
    p.add_argument('--out',default='results.csv')
    p.add_argument('--horizons',type=int,nargs='+',default=[5,15,30,60])
    for key,default in dict(fees=1.30,slip=.01,spread_factor=1.,min_ev=0.,buffer=5,
                            rate=.04,yield_rate=0.,n=2000,seed=42).items():
        p.add_argument('--'+key.replace('_','-'),type=type(default),default=default)
    a=vars(p.parse_args())
    costs=Costs(*(a.pop(k) for k in ('fees','slip','spread_factor')))
    src,out=a.pop('csv_file'),a.pop('out')
    from pathlib import Path
    audit_file=a.pop('audit')
    files=[src,out]+([audit_file] if audit_file else [])
    if len({Path(x).resolve() for x in files})!=len(files):
        p.error("Choose separate input and output files")
    from contextlib import ExitStack
    with ExitStack() as stack:
        f=stack.enter_context(open(src,newline=''))
        audit=None
        if audit_file:
            audit=csv.writer(stack.enter_context(open(audit_file,'w',newline='')))
            audit.writerow('entry rank side strike ask exit iv net_ev pop'.split())
        records=list(replay(csv.DictReader(f),costs=costs,audit=audit,**a))
    with open(out,'w',newline='') as f:
        w=csv.DictWriter(f,fieldnames='entry exit status side strike ask iv net_ev pop candidates exit_bid realized'.split())
        w.writeheader()
        w.writerows(records)
    closed=[x['realized'] for x in records if x['status']=='CLOSED']
    missing=sum(x['status']=='MISSING_EXIT' for x in records)
    print(f"{len(records)} records, {len(closed)} closed, {missing} missing exits, closed-only P&L ${sum(closed):.2f}")
    if missing:
        print("INCOMPLETE: missing exits excluded from P&L. Check data before evaluating.")
if __name__=='__main__':
    main()
