import os, sys, datetime as dt, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import journal

def series(start, closes):
    d, out = start, []
    for _ in closes:
        while d.weekday() >= 5: d += dt.timedelta(days=1)
        out.append(d); d += dt.timedelta(days=1)
    return closes, [0] * len(closes), out

class T(unittest.TestCase):
    def test_measure_excess_vs_spy(self):
        s = dt.date(2026, 1, 5)
        stock = series(s, [100, 100, 110] + [110] * 30)       # +10% on day 2 (the day after alert on day 1)
        spy = series(s, [100] * 33)
        e = {"d": "2026-01-06", "s": "X", "k": "t"}           # alert on day index 1
        self.assertTrue(journal.measure(e, stock, spy))
        self.assertAlmostEqual(e["o"]["r0"], 10.0, places=1)  # immediate reaction
        self.assertAlmostEqual(e["o"]["r5"], 0.0, places=1)   # flat afterwards
        self.assertIn("r20", e["o"])

    def test_no_outcome_yet(self):
        s = dt.date(2026, 1, 5)
        e = {"d": "2026-01-06", "s": "X", "k": "t"}
        self.assertFalse(journal.measure(e, series(s, [100, 101]), series(s, [100, 100])))   # entry day not in data yet

    def test_report_handles_pending(self):
        journal.PATH = "/tmp/_j.json"
        if os.path.exists(journal.PATH): os.remove(journal.PATH)
        self.assertIn("δεν έχει καταγραφεί", journal.report())
        journal.log("scan:dip", "AAA", "x"); journal.log("scan:dip", "AAA", "x")
        self.assertEqual(len(journal.load()), 1)              # deduped
        self.assertIn("scan:dip", journal.report())

if __name__ == "__main__": unittest.main()
