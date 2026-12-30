import unittest
from uncertainty import bootstrap, percentile


class TestUncertainty(unittest.TestCase):
    def test_percentile(self):
        self.assertEqual(percentile([1, 2, 3, 4], .5), 2.5)

    def test_date_clusters_are_resampled_not_trades(self):
        trades = [
            {"date": "2025-01-02", "net": "10"},
            {"date": "2025-01-02", "net": "10"},
            {"date": "2025-01-03", "net": "-5"},
        ]
        report = bootstrap(trades, replications=1000, seed=7)
        self.assertEqual(report["trades"], 3)
        self.assertEqual(report["dates"], 2)
        self.assertEqual(report["net_usd"], 15)
        self.assertGreaterEqual(report["median_trades"], 1)

    def test_requires_data(self):
        with self.assertRaises(ValueError):
            bootstrap([], replications=100)


if __name__ == "__main__":
    unittest.main()
