"""Reconcile the ledger and measure zero recovery on exits with no bid."""
from pathlib import Path
import sys
from decimal import Decimal
from nbbo_replay import read, save, stats

def scenario(rows):
    for r in rows:
        if r['status'] == 'CLOSED':
            expected = (Decimal(r['exit_bid']) - Decimal(r['entry_ask'])) * 100 - Decimal('3.30')
            if expected != Decimal(r['net']):
                raise ValueError(f"Ledger mismatch on {r['date']}")
            yield r
        elif r['status'] == 'NO_BID':
            yield dict(r, net=-100 * Decimal(r['entry_ask']) - Decimal('2.30'))

if __name__ == '__main__':
    folder = Path(sys.argv[1])
    rows = list(read(folder / 'decisions.csv'))
    report = []
    for model in ['current', 'upgraded']:
        trades = list(scenario(r for r in rows if r['model'] == model))
        report.append(dict(model=model, **stats(trades)))
    save(folder / 'zero_recovery.csv', report)
    print(report)
