import unittest
from walkforward import *
from qqq_0dte import call

class TestWalk(unittest.TestCase):
    def test_regimes(self):
        self.assertGreater(hmm([True]*5,.8,.65)[0],.5)
        self.assertLess(hmm([False]*5,.8,.65)[0],.5)
    def test_garch(self):
        w,a,b,v=fit_garch([.001,.002,.005,.0001]*20)
        self.assertTrue(a+b<1 and w>0)
        self.assertGreater(update((w,a,b,v),1)[3],update((w,a,b,v),0)[3])
    def test_lookahead(self):
        f={i:(100+i,101+i) for i in range(-30,285)}
        original=signs(f,0)
        f[0]=(100,1)
        self.assertEqual(original,signs(f,0))
        self.assertEqual(signal({'NQ':f,'ES':f},0),[100/70-1]*2)
    def test_minute_reversal(self):
        for direction,side in [(1,'C'),(-1,'P')]:
            bars={i:(100+direction*i*.1,100+direction*(i+1)*.1) for i in range(-30,0)}
            bars.update({i:(100,100-direction*10) for i in range(5)})
            price=call(620,620,360,.15) if side=='C' else call(620,620,360,.15,0,.04)
            q=Quote(side,620,price-.02,price+.02)
            day={t:(620,{(side,620):q}) for t in [0,5]}
            result=decide('2026-01-12',day,{'NQ':bars,'ES':bars},
                          (.000001,.1,.6,.000002),(.9,.75),.5,True,'adaptive')
            self.assertEqual(result['side'],side)
            self.assertEqual(result['exit'],'10:05')
            self.assertEqual(result['reason'],'confirmation lost')
            self.assertAlmostEqual(result['net'],-7.30)
    def test_missing_minutes(self):
        with self.assertRaises(ValueError):
            run({}, {}, Path('.'), True)
