import os, sys, unittest, datetime as dt
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import scan

U = dt.timezone.utc
def A(sym, flags, chg=0.0, vx=1.0):
    return dict(sym=sym, flags=[(k, "") for k in flags], chg=chg, vx=vx)

class ScanTests(unittest.TestCase):
    def test_market_hours(self):
        self.assertTrue(scan.market_open("US", dt.datetime(2026, 12, 3, 15, 0, tzinfo=U)))      # 10:00 NY
        self.assertFalse(scan.market_open("US", dt.datetime(2026, 12, 3, 13, 0, tzinfo=U)))     # 08:00 NY
        self.assertFalse(scan.market_open("US", dt.datetime(2026, 12, 5, 15, 0, tzinfo=U)))     # Saturday
        self.assertTrue(scan.market_open("ATHENS", dt.datetime(2026, 12, 3, 9, 0, tzinfo=U)))   # 11:00 Athens
        self.assertFalse(scan.market_open("ATHENS", dt.datetime(2026, 12, 3, 16, 0, tzinfo=U))) # 18:00 Athens
    def test_dst_summer(self):
        self.assertTrue(scan.market_open("US", dt.datetime(2026, 7, 1, 13, 45, tzinfo=U)))      # 09:45 NY (EDT)
    def test_classify(self):
        self.assertEqual(scan.classify(A("X", ["NEAR_HIGH"], chg=2, vx=2)), "breakout")
        self.assertEqual(scan.classify(A("X", ["BIG_MOVE", "OVERSOLD"], chg=-6, vx=2)), "dip")
        self.assertEqual(scan.classify(A("X", ["BIG_MOVE"], chg=6)), "spike")
        self.assertIsNone(scan.classify(A("X", [])))
    def test_dedupe(self):
        r = [A("X", ["BIG_MOVE"], chg=6), A("Y", ["BIG_MOVE"], chg=-5)]
        c = scan.new_candidates(r, {"X": ["spike"]})
        self.assertEqual([a["sym"] for a in c], ["Y"])
        self.assertEqual(c[0]["setup"], "drop")
    def test_z_filter_drops_normal_moves_for_volatile_stocks(self):
        calm = dict(A("CALM", ["BIG_MOVE"], chg=6), z=4.0, price=50)           # unusual for this stock -> kept
        wild = dict(A("WILD", ["BIG_MOVE"], chg=6), z=0.8, price=50)           # this stock moves like that every day -> dropped
        out = [a["sym"] for a in scan.new_candidates([calm, wild], {})]
        self.assertEqual(out, ["CALM"])
    def test_penny_stocks_skipped(self):
        self.assertEqual(scan.new_candidates([dict(A("PNY", ["BIG_MOVE"], chg=9), z=5, price=1.2)], {}), [])
    def test_ranked_by_unusualness(self):
        r = [dict(A("A", ["BIG_MOVE"], chg=5), z=3.0, price=20), dict(A("B", ["BIG_MOVE"], chg=5), z=6.0, price=20)]
        self.assertEqual([a["sym"] for a in scan.new_candidates(r, {})], ["B", "A"])

if __name__ == "__main__": unittest.main()
