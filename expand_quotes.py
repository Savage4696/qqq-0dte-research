from pathlib import Path
import databento as db
out=Path('dcsv')
out.mkdir(exist_ok=True)
for path in sorted(Path('cbbo').glob('*.dbn.zst')):
    dest=out/(path.name[:10]+'.csv')
    if not dest.exists(): db.DBNStore.from_file(path).to_csv(dest,pretty_ts=False)
print(len(list(out.glob('*.csv'))))
