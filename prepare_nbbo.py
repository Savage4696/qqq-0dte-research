import csv,duckdb
from multiyear import stopping,clock,write,Path
from collections import defaultdict
f=defaultdict(lambda:defaultdict(dict))
for sym in ['QQQ','ES','NQ']:
 for d,m,o,c in duckdb.sql(f"""with bars as (select ts at time zone 'America/New_York' t,open,close from 'data/{sym}.parquet'
        where ts>='2023-01-01' and ts<'2025-10-01 00:00:00+00' and volume>0)
        select t::date,hour(t)*60+minute(t)-600 m,open,close from bars where m between -30 and 284""").fetchall():
    f[str(d)][sym][m]=(o,c)
plans=[];needs=defaultdict(set)
for r in csv.DictReader(open('multiyear_results/decisions.csv')):
 d=r['date'];b=f[d];s={i:b['QQQ'][i-1][1] for i in range(286)}
 if r['reason'] not in ('regime','direction','forecast'):
    side='C' if float(r['nq'])>0 else 'P'
    horizons=[60,120,180,240,285] if r['model']=='current' else [5,15,30,60,90]
    actual=[h if r['model']=='current' else stopping(s,b,side,float(r['vol']),h)[0] for h in horizons]
    plans.append(dict(date=d,model=r['model'],side=side,spot=s[0],vol=r['vol'],forecast=r['forecast'],horizons=' '.join(map(str,horizons)),exits=' '.join(map(str,actual))))
    for k in range(round(s[0])-2,round(s[0])+3):
        symbol='QQQ   '+d.replace('-','')[2:]+side+f'{k*1000:08d}'
        needs[d,symbol].update([0]+actual)
write(Path('signals.csv'),plans)
write(Path('requests.csv'),[dict(date=d,symbol=s,times_et=' '.join(clock(m) for m in sorted(times))) for (d,s),times in needs.items()])
print(len(plans),len(set(d for d,s in needs)),len(needs),sum(map(len,needs.values())))
