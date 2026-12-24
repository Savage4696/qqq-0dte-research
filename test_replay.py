import csv
from pathlib import Path
import unittest
from replay_0dte import Costs, Quote, rank, select, replay, simulate, call

class TestReplay(unittest.TestCase):
    def setUp(self):
        with Path(__file__).with_name('sample.csv').open() as f:
            self.rows=list(csv.DictReader(f))
        self.chain=[Quote(side,k,.49,.51) for k in [619,620,621] for side in 'CP']

    def test_known_price(self):
        self.assertAlmostEqual(call(100,100,525600,.2,.05),10.45058357,7)

    def test_choice(self):
        for s,side in [(622,'C'),(618,'P')]:
            best=select(rank(620,self.chain,35,{5:[(620,0)],15:[(s,0)]},Costs()))
            self.assertEqual((best.quote.side,best.hold),(side,15))

    def test_costs(self):
        q=Quote('C',620,.49,.51)
        ranked=rank(620,[q],35,{5:[(622,0)]},Costs(1.30,.01))
        c=ranked[0]
        self.assertAlmostEqual(c.net_ev,100*(call(622,620,30,c.iv)-.01-.01-.51-.01)-1.30)
        self.assertIsNone(select(ranked,200))
        self.assertIsNone(select(rank(620,[q],35,{5:[(622,0)]},Costs(200))))

    def test_invalid_chain(self):
        qs=[Quote('C',620,1,.5), Quote('P',620,0,.01),Quote('C',600,.1,.2)]
        self.assertEqual(rank(620,qs,35,{5:[(622,0)]},Costs()),[])

    def test_no_lookahead(self):
        first=list(replay(self.rows))[0]
        self.assertEqual(first['candidates'],18)
        self.assertEqual(first['realized'],30.7)
        for row in self.rows[-6:]:
            row.update(bid='0.10',ask='0.12')
        changed=list(replay(self.rows))[0]
        for k in ('entry','exit','side','strike','net_ev'):
            self.assertEqual(first[k],changed[k])
        self.assertLess(changed['realized'],0)

    def test_missing(self):
        self.assertEqual(list(replay(self.rows[:-6]))[0]['status'],'MISSING_EXIT')

    def test_buffer(self):
        self.assertEqual(list(replay(self.rows,horizons=[31])),[])

    def test_repeatable(self):
        self.assertEqual(simulate(620,[5,10],.2),simulate(620,[10,5],.2))

    def test_rolling(self):
        for row in self.rows:
            row['vol']=''
            row['close']='2025-12-29T16:15:00-05:00'
        records=list(replay(self.rows,n=20))
        self.assertTrue(all(r['status']=='WARMUP' for r in records[:30]))
        self.assertIn('net_ev',records[30])

    def test_custom_paths(self):
        def bearish(s,hs,*args):
            return {h:[(s-3 if h==5 else s,-.01)] for h in hs}
        first=list(replay(self.rows,forecast=bearish))[0]
        self.assertEqual(first['side'],'P')
        self.assertEqual((first['exit']-first['entry']).seconds,300)

if __name__=='__main__':
    unittest.main()
