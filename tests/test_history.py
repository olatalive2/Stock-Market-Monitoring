import os, sys, unittest, datetime as dt
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import history, upcoming

class HistoryTests(unittest.TestCase):
    def test_q4_derived(self):
        annual = {"2025-12-31": 100.0}
        q = {"2025-03-31": 20.0, "2025-06-30": 25.0, "2025-09-30": 25.0}
        out = history.with_q4(q, annual); self.assertAlmostEqual(out["2025-12-31"], 30.0)
    def test_q4_not_derived_if_missing_quarter(self):
        self.assertNotIn("2025-12-31", history.with_q4({"2025-03-31": 20.0, "2025-06-30": 25.0}, {"2025-12-31": 100.0}))
    def test_price_block(self):
        c = [100, 120, 60, 90]; d = [dt.date(2026, 1, i + 1) for i in range(4)]
        p = history.price_block(c, d); self.assertAlmostEqual(p["max_drawdown_5y"], -50.0); self.assertEqual(p["high_5y"], 120)
    def test_reactions_window(self):
        d = [dt.date(2026, 1, 5) + dt.timedelta(days=i) for i in range(5)]       # 5,6,7,8,9 Jan
        c = [100, 100, 110, 121, 121]
        rec = {"form": ["8-K", "10-Q"], "filingDate": ["2026-01-07", "2026-01-07"], "items": ["2.02,9.01", ""]}
        r = history.earnings_reactions(rec, c, d)          # before=close on 6th(100) -> after=close on 8th(121)
        self.assertEqual(len(r), 1); self.assertAlmostEqual(r[0]["move_pct"], 21.0)
    def test_reaction_summary_missing_db(self): self.assertEqual(history.reaction_summary("NOSUCH"), "")

class UpcomingTests(unittest.TestCase):
    def test_jobs_first_friday(self):
        self.assertEqual(upcoming.jobs_report_dates(dt.date(2026, 12, 1), dt.date(2026, 12, 31)), [dt.date(2026, 12, 4)])
        self.assertEqual(upcoming.jobs_report_dates(dt.date(2026, 12, 5), dt.date(2026, 12, 31)), [])

if __name__ == "__main__": unittest.main()
