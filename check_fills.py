"""Separate sensitivity calculation, never used by either selector."""
from multiyear import *
from synthetic import width
from datetime import datetime,timedelta
def read(path):
    with path.open() as f:return list(csv.DictReader(f))
def check(folder,out):
    trades=read(out/'trades.csv')
    table={(1,r['side'],r['bucket']):float(r['width']) for r in read(out/'spreads.csv')}
    db=duckdb.connect()
    db.execute('SET threads=3')
    db.execute('create table needed(i integer,leg varchar, local_time timestamp,k double,side varchar)')
    values=[]
    for i,r in enumerate(trades):
        for leg,t in [('buy','10:00'),('sell',r['exit'])]:
            values.append((i,leg,datetime.fromisoformat(r['date']+'T'+t)-timedelta(minutes=1),
                           float(r['strike']),r['side']))
    db.executemany('insert into needed values (?,?,?,?,?)',values)
    for age in [0,5]:
        match(db,folder,out,trades,table,age)

def match(db,folder,out,trades,table,age):
    result=db.execute("""select n.i,n.leg,o.close,q.close,n.k,n.side
        from read_parquet(?) o join needed n on o.ts between (n.local_time at time zone 'America/New_York') - ? * interval '1 minute' and (n.local_time at time zone 'America/New_York')
        and o.expiry=n.local_time::date and o.strike=n.k and o."right"=n.side
        join read_parquet(?) q on q.ts=o.ts
        where o.volume>0 and o.expiry between '2023-01-01' and '2025-09-30' qualify row_number() over(partition by n.i,n.leg order by o.ts desc)=1""",
        [[str(folder/f'{y}.parquet') for y in range(2023,2026)],age,str(folder/'QQQ.parquet')]).fetchall()
    lookup={(i,leg):(p,width(table,1,side,k,s)) for i,leg,p,s,k,side in result}
    assert len(lookup)==len(result)
    for i,r in enumerate(trades):
        a,w=lookup.get((i,'buy'),(None,0))
        b,v=lookup.get((i,'sell'),(None,0))
        r.update(entry_print=a,exit_print=b,proxy_net=pnl(a+w/2,max(0,b-v/2)) if a and b else None)
    write(out/('fill_check.csv' if not age else 'prior5_fills.csv'),trades)
    check=[]
    for model in ['current','upgraded']:
        sub=[r for r in trades if r['model']==model]
        valid=[r for r in sub if r['proxy_net']!=None]
        for col in ['net','proxy_net']:
            check.append(dict(model=model,price=col,missing=len(sub)-len(valid),
                              **stats([float(r[col]) for r in valid])))
    write(out/('matched.csv' if not age else 'prior5_summary.csv'),check)
    print(check)
if __name__=='__main__':
    check(Path(sys.argv[1] if len(sys.argv)>1 else 'data'),Path('multiyear_results'))
