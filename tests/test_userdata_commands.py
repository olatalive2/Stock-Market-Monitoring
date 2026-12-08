import os, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import userdata, commands, analysts

class T(unittest.TestCase):
    def setUp(self):
        d = tempfile.mkdtemp(); userdata.WL = d + "/w.json"; userdata.PF = d + "/p.json"
    def test_add_remove_validation(self):
        self.assertTrue(userdata.add_watch("NVDA")); self.assertFalse(userdata.add_watch("NVDA"))
        self.assertEqual(userdata.watchlist(), ["NVDA"]); self.assertTrue(userdata.remove_watch("NVDA")); self.assertFalse(userdata.remove_watch("NVDA"))
        self.assertFalse(userdata.valid("bad!!")); self.assertFalse(userdata.valid("")); self.assertTrue(userdata.valid("BRK.B"))
    def test_hold_unhold_and_extra_symbols(self):
        userdata.hold("AAPL", 10, 150); userdata.add_watch("AMD")
        self.assertEqual(userdata.portfolio()["AAPL"], {"shares": 10, "cost": 150}); self.assertEqual(userdata.extra_symbols(), ["AMD", "AAPL"])
        self.assertTrue(userdata.unhold("AAPL")); self.assertFalse(userdata.unhold("AAPL"))
    def test_corrupt_file_is_safe(self):
        open(userdata.WL, "w").write("{not json"); self.assertEqual(userdata.watchlist(), [])
    def test_commands(self):
        self.assertIn("Εντολές", commands.handle("/help")); self.assertIn("έγκυρο", commands.handle("/add !!"))
        self.assertIn("Προστέθηκε", commands.handle("/add amd")); self.assertIn("AMD", commands.handle("/list"))
        self.assertIn("10 τεμάχια", commands.handle("/hold AAPL 10 150,5")); self.assertEqual(userdata.portfolio()["AAPL"]["cost"], 150.5)
        self.assertIn("Δεν κατάλαβα", commands.handle("/zzz")); self.assertIn("Εντολές", commands.handle("/start@mybot"))
    def test_analyst_line(self):
        self.assertEqual(analysts.line(None), "")
        self.assertIn("+10%", analysts.line(dict(target=110.0, low=90, high=130, buy=5, hold=2, sell=1, upside=10.0)))

if __name__ == "__main__": unittest.main()

class TNet(unittest.TestCase):
    def test_api_retries_then_succeeds(self):
        import requests, time
        os.environ["TELEGRAM_BOT_TOKEN"] = "1:x"; calls = []
        class R: status_code = 200
        def fake(url, **kw):
            calls.append(1)
            if len(calls) < 3: raise requests.ConnectionError("reset")
            return R()
        old, olds = requests.post, time.sleep
        requests.post, time.sleep = fake, lambda s: None
        try: self.assertEqual(commands.api("getUpdates").status_code, 200); self.assertEqual(len(calls), 3)
        finally: requests.post, time.sleep = old, olds
    def test_ack_failure_is_not_fatal_and_processes_nothing(self):
        import requests, time
        os.environ.update(TELEGRAM_BOT_TOKEN="1:x", TELEGRAM_CHAT_ID="5"); seen = []
        class R:
            status_code = 200
            def json(self): return {"result": [{"update_id": 7, "message": {"text": "/help", "chat": {"id": 5}}}]}
        n = []
        def fake(url, **kw):
            n.append(kw.get("data", {}))
            if "offset" in kw.get("data", {}): raise requests.ConnectionError("reset")
            return R()
        old, olds, oh = requests.post, time.sleep, commands.handle
        requests.post, time.sleep, commands.handle = fake, lambda s: None, lambda t: seen.append(t) or "x"
        try: self.assertEqual(commands.run(), 0); self.assertEqual(seen, [])
        finally: requests.post, time.sleep, commands.handle = old, olds, oh
