import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import events

class EventTests(unittest.TestCase):
    def test_bankruptcy_is_critical(self):
        sev, d = events.severity(["1.03", "9.01"])
        self.assertEqual(sev, "critical"); self.assertEqual(len(d), 1)
    def test_earnings_important(self):
        self.assertEqual(events.severity(["2.02", "9.01"])[0], "important")
    def test_noise_ignored(self):
        self.assertEqual(events.severity(["9.01", "7.01", "8.01"]), (None, []))
    def test_mixed_takes_highest(self):
        self.assertEqual(events.severity(["2.02", "4.02"])[0], "critical")
    def test_pick_new(self):
        items = [{"acc": "a"}, {"acc": "b"}]
        self.assertEqual(events.pick_new(items, {"a": "d"}, lambda x: x["acc"]), [{"acc": "b"}])
    def test_hid_stable(self):
        self.assertEqual(events.hid("A", "t"), events.hid("A", "t")); self.assertNotEqual(events.hid("A", "t"), events.hid("B", "t"))
    def test_llm_worthy(self):
        self.assertTrue(events.llm_worthy({"event": "bankruptcy", "risk": "high", "sentiment": -2}))
        self.assertFalse(events.llm_worthy({"event": "analyst", "risk": "low", "sentiment": 1}))
        self.assertFalse(events.llm_worthy(None))
    def test_prune(self):
        st = {"filings": {"old": "2026-11-01", "new": "2026-12-03"}, "news": {}}
        events.prune(st, "2026-12-03"); self.assertEqual(list(st["filings"]), ["new"])

    def test_strong_hit(self):
        self.assertEqual(events.strong_hit("Company files for bankruptcy protection"), "πτώχευση")
        self.assertEqual(events.strong_hit("TITAN agrees to buy concrete operations"), "συμφωνία εξαγοράς")
        self.assertIsNone(events.strong_hit("CEO acquires 5,600 shares as part of award"))
        self.assertIsNone(events.strong_hit("Analyst Downgrades Target to Sell"))

if __name__ == "__main__": unittest.main()
