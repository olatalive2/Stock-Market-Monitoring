import os, sys, datetime as dt, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import ideas

def stock(**kw):
    a = dict(sym="AAA", market="US", price=100, cur="USD", score=70, trend="↑", chg=1, chg20=5, rsi=55, vx=1, fund_pts=3, llm={"risk": "low", "sentiment": 1},
             fund={"rev_growth": 20, "net_margin": 20, "pe": 20, "debt_equity": 0.3, "cash_conv": 1.0, "profitable": True})
    a.update(kw); return a

class T(unittest.TestCase):
    def test_good_idea_passes(self): self.assertEqual(len(ideas.pick([stock()])), 1)
    def test_no_fundamentals_no_idea(self): self.assertEqual(ideas.pick([stock(fund=None)]), [])
    def test_high_risk_or_negative_news_excluded(self):
        self.assertEqual(ideas.pick([stock(llm={"risk": "high", "sentiment": 0})]), [])
        self.assertEqual(ideas.pick([stock(llm={"risk": "low", "sentiment": -1})]), [])
    def test_no_chasing(self):
        self.assertEqual(ideas.pick([stock(chg=9)]), [])
        self.assertEqual(ideas.pick([stock(rsi=80)]), [])
    def test_downtrend_excluded(self): self.assertEqual(ideas.pick([stock(trend="↓")]), [])
    def test_imminent_earnings_excluded_and_near_flagged(self):
        t = dt.date(2026, 12, 8)
        self.assertEqual(ideas.pick([stock()], lambda s: (t + dt.timedelta(days=2), ""), today=t), [])
        r = ideas.pick([stock()], lambda s: (t + dt.timedelta(days=7), ""), today=t)
        self.assertTrue(any("αποτελέσματα" in x for x in r[0]["risks"]))
    def test_empty_message_is_explicit(self): self.assertIn("καμία μετοχή", "\n".join(ideas.format_ideas([])))
    def test_etf_and_non_us_skipped(self):
        self.assertEqual(ideas.pick([stock(sym="SPY"), stock(market="ATHENS")]), [])

if __name__ == "__main__": unittest.main()
