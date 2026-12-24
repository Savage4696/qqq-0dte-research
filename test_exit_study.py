import unittest
from exit_study import trade

class ExitStudyTests(unittest.TestCase):
    path = ({'date':'2025-01-02'}, 200, [('10:01',9.70),('10:02',10.70),('10:03',-4.30)])

    def test_after_cost_target(self):
        self.assertEqual(trade(self.path,5)['exit'],'10:02')

    def test_delay(self):
        self.assertEqual(trade(self.path,5,True)['net'],-4.30)

    def test_fallback(self):
        self.assertEqual(trade(self.path,0),trade(self.path,10))
