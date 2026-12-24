import unittest
from multiyear import *

class ReplayTests(unittest.TestCase):
    def test_stop_both_sides(self):
        for side,sign in [('P',-1),('C',1)]:
            s={0:100,1:100+sign,2:100+.5*sign}
            self.assertEqual(stopping(s,{},side,.3,3),(2,'trailing_stop'))
            self.assertEqual(stopping(s,{},side,1.,3),(3,'scheduled'))
    def test_reversal(self):
        s={i:100 for i in range(16)}
        f={t:{i:(102,100) for i in range(15)} for t in ['NQ','ES']}
        self.assertEqual(stopping(s,f,'C',.3,15),(10,'reversal'))
        self.assertEqual(stopping(s,f,'P',.3,15),(15,'scheduled'))
    def test_ridge(self):
        data=[([i,1],2*i) for i in range(-20,21)]
        self.assertAlmostEqual(predict(data,[0,1]),0)
        self.assertAlmostEqual(predict(data,[3,1]),4)
    def test_no_future_entry(self):
        bars={t:{i:(500+i,501+i) for i in range(-30,285)} for t in ['ES','NQ','QQQ']}
        earlier=features(bars)
        for t in bars:
            bars[t][0]=(100,99)
        self.assertEqual(features(bars),earlier)
    def test_orders(self):
        spots={m:500. for m in range(286)}
        iv={(t,j):.15 for t in ANCHORS for j in range(-2,3)}
        table={(1,t,b):.04 for t in 'CP' for b in ('near','outer')}
        day=market({m:spots[m] for m in ANCHORS},iv,table)
        for side,sign in [('C',1),('P',-1)]:
            bars={t:{i:(500+i*sign,500+(i+1)*sign) for i in range(-30,285)} for t in ['NQ','ES']}
            row=alt('2023-01-06',day,bars,spots,(0,0,0,.6**2/YEAR),{side:(.8,.7)},sign*.001,iv,table)
            self.assertEqual(row['side'],side)
            self.assertEqual(row['net'],pnl(row['ask'],row['bid']))
