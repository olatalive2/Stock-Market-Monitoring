import unittest, os, tempfile, datetime as dt
import alerts, watch, userdata, portfolio, snapshot, ideas, brief

UTC = dt.timezone.utc
class T(unittest.TestCase):
    def test_quiet_hours_athens(self):
        self.assertTrue(alerts.is_quiet(dt.datetime(2026, 12, 9, 21, 30, tzinfo=UTC)))   # 23:30 Athens
        self.assertTrue(alerts.is_quiet(dt.datetime(2026, 12, 9, 5, 0, tzinfo=UTC)))     # 07:00 Athens
        self.assertFalse(alerts.is_quiet(dt.datetime(2026, 12, 9, 6, 30, tzinfo=UTC)))   # 08:30 Athens
        self.assertFalse(alerts.is_quiet(dt.datetime(2026, 12, 9, 15, 0, tzinfo=UTC)))
    def test_dedupe(self):
        p = os.path.join(tempfile.mkdtemp(), "s.json")
        self.assertEqual(len(alerts.fresh([("a", "x"), ("b", "y")], path=p)), 2)
        alerts.mark("a", path=p)
        self.assertEqual([k for k, _ in alerts.fresh([("a", "x"), ("b", "y")], path=p)], ["b"])
        self.assertTrue(alerts.seen("a", path=p)); self.assertFalse(alerts.seen("a", day="2000-01-01", path=p))
    def test_big_move_threshold_5pct(self):
        self.assertEqual(watch.signals("X", dict(price=100, chg=4.9, cur="USD")), [])
        self.assertEqual(watch.signals("X", dict(price=100, chg=5.0, cur="USD"))[0][0], "move:X:up")
        self.assertEqual(watch.signals("X", dict(price=100, chg=-5.5, cur="USD"))[0][0], "move:X:dn")
    def test_levels(self):
        k = lambda lv, px: [x[0] for x in watch.signals("X", dict(price=px, chg=0, cur="USD"), lv)]
        self.assertEqual(k({"target": 110}, 108.5), ["target:X:near"]); self.assertEqual(k({"target": 110}, 110.5), ["target:X:hit"])
        self.assertEqual(k({"stop": 90}, 91), ["stop:X:near"]); self.assertEqual(k({"stop": 90}, 89), ["stop:X:hit"])
        self.assertEqual(k({"target": 130, "stop": 80}, 100), [])
    def test_userdata_levels_and_commands(self):
        d = tempfile.mkdtemp(); userdata.LV = os.path.join(d, "lv.json"); userdata.WL = os.path.join(d, "wl.json"); userdata.PF = os.path.join(d, "pf.json")
        import commands
        self.assertIn("Στόχος", commands.handle("/target aapl 400")); self.assertIn("Στοπ", commands.handle("/stop AAPL 320"))
        self.assertEqual(userdata.levels()["AAPL"], {"target": 400.0, "stop": 320.0}); self.assertIn("AAPL", userdata.extra_symbols())
        self.assertIn("τιμή", commands.handle("/target AAPL"))
        self.assertIn("στόχος 400", commands.handle("/levels")); self.assertIn("Σβήστηκαν", commands.handle("/clear AAPL")); self.assertEqual(userdata.levels(), {})
    def test_portfolio_summary_concentration(self):
        res = {"A": dict(price=100, chg=1, chg5=2), "B": dict(price=50, chg=-1, chg5=0)}
        pf = {"A": dict(shares=8, cost=80), "B": dict(shares=4)}
        sm = portfolio.summarize(pf, res, dict(chg=0.5, chg5=1), {"A": {"stop": 90}}, sector=lambda s: "Tech")
        self.assertAlmostEqual(sm["total"], 1000); self.assertEqual(sm["conc"], {"Tech": 100.0})
        self.assertAlmostEqual(sm["day"], (800 * 1 + 200 * -1) / 1000); self.assertAlmostEqual(sm["pl"], (1000 / (640)) * 100 - 100 + 0, delta=40)
        self.assertIn("A", portfolio.summary_html(pf, res, dict(chg=0.5, chg5=1), {}, [], sector=lambda s: "Tech"))
    def test_streak_and_conf(self):
        h = [{"ideas": ["A"]}, {"ideas": ["A", "B"]}, {"ideas": ["A", "B"]}]
        self.assertEqual(snapshot.streak("A", h), 3); self.assertEqual(snapshot.streak("B", h), 2); self.assertEqual(snapshot.streak("C", h), 0)
        t = brief.ideas_table([dict(sym="A", score=70, conf=5, conf_total=6, pro=[], risks=[])], {"A": 2})
        self.assertIn("5/6", t[1]); self.assertIn("3×", t[1])
    def test_movers_table_no_duplicates(self):
        rs = [dict(sym="A", price=1, chg=4, chg5=1, score=50, trend="↑")]
        self.assertEqual(len(brief.movers_table(rs)), 2)
if __name__ == "__main__": unittest.main()

class R(unittest.TestCase):
    def test_analyst_change(self):
        import radar
        p = dict(target=100, buy=10, hold=5, sell=1)
        self.assertEqual(radar.analyst_change(p, dict(target=102, buy=10, hold=5, sell=1)), "")
        self.assertIn("τιμή-στόχος", radar.analyst_change(p, dict(target=106, buy=10, hold=5, sell=1)))
        self.assertIn("συστάσεις", radar.analyst_change(p, dict(target=100, buy=8, hold=5, sell=3)))
        self.assertEqual(radar.analyst_change(None, p), "")
    def test_regex_and_yoy(self):
        import radar
        self.assertTrue(radar.RATING.search("Goldman downgrades Tesla to Sell")); self.assertFalse(radar.RATING.search("Tesla opens new factory"))
        self.assertTrue(radar.FDA.search("FDA approves Lilly obesity pill")); self.assertTrue(radar.FDA.search("Phase 3 trial hits endpoint"))
        s = [(f"2025-{m:02d}-01", 100.0 + m) for m in range(1, 13)] + [("2026-01-01", 120.0), ("2026-02-01", 123.0)]
        d, now, prev = radar.yoy(s); self.assertEqual(d, "2026-02-01"); self.assertAlmostEqual(now, (123 / 102 - 1) * 100); self.assertIsNone(radar.yoy(s[:5]))
    def test_macro_reminders(self):
        import radar, upcoming
        upcoming.fomc_dates = lambda: []
        n = dt.datetime(2026, 12, 9, 16, 0, tzinfo=UTC)          # 18:00 Athens, day before CPI (2026-12-10)
        self.assertTrue(any(k.endswith("CPI:pre") for k, _ in radar.macro_items(n, {})))
        m = dt.datetime(2026, 12, 10, 7, 0, tzinfo=UTC)          # 09:00 Athens, CPI day
        self.assertTrue(any(k.endswith("CPI:day") for k, _ in radar.macro_items(m, {})))
