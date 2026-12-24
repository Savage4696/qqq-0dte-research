"""Metadata requests only. No historical download or purchase."""
import databento as db
from nbbo_replay import read,ROOT,ET,datetime
from datetime import timedelta
from collections import defaultdict
from decimal import Decimal
import time
groups=defaultdict(list)
for r in read(ROOT/'requests.csv'):
    groups[r['date']].append(r)
client=db.Historical()
total=Decimal(0)
for d,rows in groups.items():
    start=datetime.fromisoformat(d+'T09:59').replace(tzinfo=ET)
    end=datetime.fromisoformat(d+'T'+max(t for r in rows for t in r['times_et'].split())).replace(tzinfo=ET)+timedelta(minutes=1)
    total+=Decimal(str(client.metadata.get_cost(dataset='OPRA.PILLAR',schema='cbbo-1m',
        symbols=[r['symbol'] for r in rows],stype_in='raw_symbol',start=start,end=end)))
    time.sleep(.25)
print('Estimated USD before available credits:',total)
