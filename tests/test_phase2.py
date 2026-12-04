import os, sys, json, unittest
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import score, llm

def stock(**kw):
    a = dict(trend="→", chg20=0.0, rsi=50, vx=1.0, chg=0.0, news=[], filings=[])
    a.update(kw); return a

class ScoreTests(unittest.TestCase):
    def test_neutral_is_50(self): self.assertEqual(score.score(stock())[0], 50)
    def test_bounds(self):
        hi = stock(trend="↑", chg20=50, rsi=20, vx=3, chg=5, filings=[("SC 13D", "d", "")])
        lo = stock(trend="↓", chg20=-50, rsi=80, vx=3, chg=-5)
        self.assertLessEqual(score.score(hi, {"sentiment": 2})[0], 100)
        self.assertGreaterEqual(score.score(lo, {"sentiment": -2, "risk": "high"})[0], 0)
    def test_llm_overrides_keywords(self):
        a = stock(news=[("x", ["good"])] * 10)
        self.assertEqual(score.score(a)[0], 50 + 16)
        self.assertEqual(score.score(a, {"sentiment": -1})[0], 50 - 8)
    def test_bad_news_lowers(self):
        self.assertLess(score.score(stock(news=[("x", ["bad"])]))[0], 50)

class LLMTests(unittest.TestCase):
    def test_no_key_returns_empty(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(llm.analyze_news({"AAPL": ["h"]}), {})
    def test_clean_sanitises(self):
        out = llm.clean({"A": {"sentiment": 9, "event": "weird", "risk": "x", "summary": "s"}, "B": "junk"}, ["A", "B", "C"])
        self.assertEqual(out["A"], {"sentiment": 2, "event": "other", "risk": "low", "summary": "s"})
        self.assertNotIn("B", out); self.assertNotIn("C", out)
    def test_happy_path(self):
        resp = mock.Mock(); resp.raise_for_status = lambda: None; resp.status_code = 200
        resp.json.return_value = {"candidates": [{"content": {"parts": [{"text": json.dumps(
            {"TSLA": {"sentiment": 1, "event": "acquisition_rumor", "risk": "medium", "summary": "Φήμες συγχώνευσης"}})}]}}]}
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "k"}), mock.patch("llm.requests.post", return_value=resp):
            out = llm.analyze_news({"TSLA": ["Tesla merger talks"]})
        self.assertEqual(out["TSLA"]["event"], "acquisition_rumor")
    def test_digest_no_key(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(llm.digest(["x"]), [])
    def test_digest_happy(self):
        resp = mock.Mock(); resp.raise_for_status = lambda: None; resp.status_code = 200
        resp.json.return_value = {"candidates": [{"content": {"parts": [{"text": json.dumps({"bullets": ["α", 5, "β"]})}]}}]}
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "k"}), mock.patch("llm.requests.post", return_value=resp):
            self.assertEqual(llm.digest(["f"]), ["α", "β"])
    def test_model_fallback(self):
        bad = mock.Mock(); bad.status_code = 404
        good = mock.Mock(); good.status_code = 200; good.raise_for_status = lambda: None
        good.json.return_value = {"candidates": [{"content": {"parts": [{"text": "{\"bullets\": [\"ok\"]}"}]}}]}
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "k"}), mock.patch("llm.requests.post", side_effect=[bad, good]) as p:
            self.assertEqual(llm.digest(["f"]), ["ok"])
        self.assertEqual(p.call_count, 2)
        self.assertNotIn("key", (p.call_args.kwargs.get("params") or {}))
    def test_commentary_no_key(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(llm.commentary("data"), [])
    def test_failure_degrades(self):
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "k"}), mock.patch("llm.requests.post", side_effect=RuntimeError("boom")):
            self.assertEqual(llm.analyze_news({"A": ["h"]}), {})

if __name__ == "__main__": unittest.main()
