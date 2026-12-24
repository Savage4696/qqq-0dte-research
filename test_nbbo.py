import unittest
from nbbo_replay import decision, stats
from sensitivity import scenario

class ReplayTests(unittest.TestCase):
    def test_missing_chain(self):
        signal = dict(date='2024-01-02', side='C', spot=400, vol=.2,
                      horizons='60', model='current')
        self.assertEqual(decision(signal, {})['status'], 'MISSING_ENTRY')

    def test_recovery(self):
        row = dict(status='NO_BID', entry_ask='0.50')
        self.assertEqual(stats(list(scenario([row])))['net_usd'], -52.30)

    def test_peak_from_zero(self):
        self.assertEqual(stats([dict(net=v) for v in [-5, 9, -6, -3]])['drawdown_usd'], 9)

    def test_ledger(self):
        row = dict(status='CLOSED', entry_ask='1', exit_bid='1.25', net='21.70')
        self.assertEqual(list(scenario([row])), [row])
