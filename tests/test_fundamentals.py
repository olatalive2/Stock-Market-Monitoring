import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import fundamentals as F

def fy(end, start, val, filed="2026-02-01"): return dict(form="10-K", end=end, start=start, val=val, filed=filed)

FACTS = {"us-gaap": {
    "Revenues": {"units": {"USD": [fy("2024-12-31", "2024-01-01", 100)]}},                      # old tag
    "RevenueFromContractWithCustomerExcludingAssessedTax": {"units": {"USD": [fy("2025-12-31", "2025-01-01", 120)]}},  # new tag
    "NetIncomeLoss": {"units": {"USD": [fy("2024-12-31", "2024-01-01", 10), fy("2025-12-31", "2025-01-01", 18)]}},
    "EarningsPerShareDiluted": {"units": {"USD/shares": [fy("2024-12-31", "2024-01-01", 1.0), fy("2025-12-31", "2025-01-01", 1.5)]}},
    "StockholdersEquity": {"units": {"USD": [dict(form="10-K", end="2025-12-31", val=100, filed="2026-02-01")]}},
    "LongTermDebt": {"units": {"USD": [dict(form="10-K", end="2025-12-31", val=50, filed="2026-02-01")]}},
}}

class FundTests(unittest.TestCase):
    def test_merges_tags_across_years(self):
        m = F.compute(FACTS, price=30)
        self.assertAlmostEqual(m["rev_growth"], 20.0); self.assertAlmostEqual(m["pe"], 20.0)
        self.assertAlmostEqual(m["net_margin"], 15.0); self.assertAlmostEqual(m["debt_equity"], 0.5)
        self.assertEqual(m["fy_end"], "2025-12-31")
    def test_ignores_quarterly_spans(self):
        facts = {"us-gaap": {"Revenues": {"units": {"USD": [fy("2025-03-31", "2025-01-01", 5)]}}, "NetIncomeLoss": {"units": {"USD": []}}}}
        self.assertIsNone(F.compute(facts))
    def test_quality_and_flags(self):
        good = dict(profitable=True, rev_growth=25, pe=20, debt_equity=0.5)
        bad = dict(profitable=False, rev_growth=-10, pe=None, debt_equity=5)
        self.assertGreater(F.quality_points(good), 5); self.assertLess(F.quality_points(bad), -5)
        self.assertTrue({"ζημιογόνα", "πτώση εσόδων", "υψηλό χρέος"} <= set(F.notes(bad)[1]))
        self.assertLessEqual(abs(F.quality_points(good)), 12)

    def test_cached_negative_result_does_not_crash(self):
        import json, tempfile, datetime as dt
        from unittest import mock
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "c.json")
            json.dump({"XOM": {"date": dt.date.today().isoformat(), "m": None}}, open(path, "w"))
            with mock.patch.object(F, "CACHE", path), mock.patch.object(F.agent, "cik_map", return_value={"XOM": "0000034088"}):
                self.assertIsNone(F.get_metrics("XOM", 100.0))

if __name__ == "__main__": unittest.main()
