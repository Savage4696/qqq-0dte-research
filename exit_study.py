"""Historical target study. Inputs: local decisions, expanded CBBO CSV directory, output folder."""
import sys
from pathlib import Path
from datetime import datetime
from nbbo_replay import read,save,stats,ET

def paths(decisions,folder):
    for r in read(decisions):
        if r['status'] not in ('CLOSED','NO_BID'):
            continue
        ask=round(float(r['entry_ask'])*100)
        strike=int(float(r['strike'])*1000)
        prices={}
        for row in read(folder/(r['date']+'.csv')):
            if not row['symbol'].endswith(r['side']+f'{strike:08}'):
                continue
            t=datetime.fromtimestamp(int(row['ts_recv'])/1e9,ET)
            assert str(t.date())==r['date']
            hh=t.strftime('%H:%M')
            if hh=='10:00':
                assert round(float(row['ask_px_00'])*100)==ask
            if '10:00'<hh<=r['exit']:
                b,a=float(row['bid_px_00']),float(row['ask_px_00'])
                if 0<b<=a and int(row['bid_sz_00'])>0:
                    prices[hh]=round(b*100)-ask-3.30
        if r['status']=='NO_BID':
            prices[r['exit']]=-ask-2.30
        else:
            assert abs(prices[r['exit']]-float(r['net']))<1e-6
        yield r,ask,sorted(prices.items())

def trade(path,target,delay=False):
    r,ask,series=path
    for i,(t,net) in enumerate(series):
        if target and net>=target*ask/100:
            t,net=series[min(i+int(delay),len(series)-1)]
            break
    return dict(date=r['date'],exit=t,net=round(net,2))

def report(rows):
    pos=[r['net'] for r in rows if r['net']>0]
    neg=[r['net'] for r in rows if r['net']<0]
    return dict(**stats(rows),avg_win=round(sum(pos)/max(len(pos),1),2),
                avg_loss=round(sum(neg)/max(len(neg),1),2))

def run(decisions,folder,out):
    data=list(paths(decisions,folder))
    out.mkdir(exist_ok=True,parents=True)
    results=[]
    for model in ['upgraded','current']:
        for filt in ['all','tight','ev']:
            subset=[p for p in data if p[0]['model']==model and
                    (filt=='all' or (filt=='tight' and round(100*float(p[0]['entry_bid']))>=p[1]-2)
                     or (filt=='ev' and float(p[0]['ev'])>=5))]
            for target in [0,5,10,15,20,30]:
                for delay in ([False,True] if target else [False]):
                    trades=[trade(p,target,delay) for p in subset]
                    for period in ['train','2025','all']:
                        rows=[r for r in trades if period=='all' or (period=='2025')==r['date'].startswith('2025')]
                        results.append(dict(model=model,entry=filt,target_pct=target,delay=int(delay),
                                            period=period,**report(rows)))
    save(out/'targets.csv',results)
    for m in ['upgraded','current']:
        valid=[r for r in results if r['period']=='train' and r['model']==m and r['trades']>=50 and
               r['net_usd']>0 and not r['delay']]
        print(m,'training pick',max(valid,key=lambda r:(r['win_pct'],r['net_usd']),default=None))
    # Fixed follow-up diagnostics for the training pick, keeping entry selection fixed.
    chosen=[p for p in data if p[0]['model']=='upgraded' and float(p[0]['ev'])>=5]
    checks=[]
    for extra in (0,2,4,6):
        adjusted=[trade((r,a,[(t,round(v-extra,2)) for t,v in series]),5)
                  for r,a,series in chosen]
        if not extra:
            save(out/'selected.csv',adjusted)
        for year in ('2023','2024','2025','all'):
            sample=[r for r in adjusted if year=='all' or r['date'].startswith(year)]
            checks.append(dict(year=year,extra_usd=extra,**report(sample),
                               excluding_best=round(sum(r['net'] for r in sample)-max((r['net'] for r in sample),default=0),2)))
    save(out/'sensitivity.csv',checks)

if __name__=='__main__':
    run(*map(Path,sys.argv[1:]))
