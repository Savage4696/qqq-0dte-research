import unittest
from math import exp
from synthetic import market, surface, ANCHORS, YEAR
from qqq_0dte import call

class SimulatorTests(unittest.TestCase):
    def setUp(self):
        self.table={(1,s,b):.04 for s in 'CP' for b in ['near','outer']}
        self.vol=surface([{(m,j):.2 for m in ANCHORS for j in range(-2,3)}]*20)
        self.spots={m:620. for m in ANCHORS}
    def test_parity(self):
        for m,(s,chain) in market(self.spots,self.vol,self.table).items():
            for k in range(618,623):
                c,p=chain['C',k],chain['P',k]
                self.assertAlmostEqual(c.ask-c.bid,.04)
                self.assertAlmostEqual((c.ask+c.bid)/2,call(s,k,360-m,.2),delta=.0051)
                self.assertAlmostEqual(c.ask-p.ask,s-k*exp(-.04*(360-m)/YEAR),delta=.0101)
    def test_entry_is_independent(self):
        before=market(self.spots,self.vol,self.table)
        self.spots[285]+=9
        after=market(self.spots,self.vol,self.table)
        self.assertEqual(before[0],after[0])
        self.assertNotEqual(before[285],after[285])
    def test_times(self):
        base=market(self.spots,self.vol,self.table)
        self.vol[285,0]=.35
        other=market(self.spots,self.vol,self.table)
        self.assertEqual(base[0],other[0])
        self.assertGreater(other[285][1]['P',620].ask,base[285][1]['P',620].ask)
