import os, sys, unittest
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import feed, universe, llm

ATOM = """<feed><entry><title>8-K - TWFG, Inc. (0002007596) (Filer)</title><updated>2026-12-04T10:59:46-05:00</updated>
<summary type="html">&lt;b&gt;Filed:&lt;/b&gt; 2026-12-04 &lt;b&gt;AccNo:&lt;/b&gt; 0002007596-26-000019 &lt;b&gt;Size:&lt;/b&gt; 165 KB &lt;br&gt;Item 5.02: Departure of Directors&lt;br&gt;Item 9.01: Exhibits</summary></entry>
<entry><title>4 - Weisbord Robert (0001600353) (Reporting)</title><updated>2026-12-04T11:10:13-05:00</updated>
<summary type="html">&lt;b&gt;AccNo:&lt;/b&gt; 0001600353-26-000008</summary></entry>
<entry><title>4 - Sinclair, Inc. (0001971213) (Issuer)</title><updated>2026-12-04T11:10:13-05:00</updated>
<summary type="html">&lt;b&gt;AccNo:&lt;/b&gt; 0001600353-26-000008</summary></entry></feed>"""

TABLE = """<table id="constituents"><tbody><tr><th>Symbol</th><th>Security</th><th>Sector</th></tr>
<tr><td><a class="external text">MMM</a></td><td><a>3M</a></td><td>Industrials</td></tr>
<tr><td><a class="external text">BRK.B</a></td><td>Berkshire</td><td>Financials</td></tr></tbody></table>"""

class FeedTests(unittest.TestCase):
    def test_parse_extracts_items_and_roles(self):
        e = feed.parse(ATOM)
        self.assertEqual(e[0]["form"], "8-K"); self.assertEqual(e[0]["items"], ["5.02", "9.01"]); self.assertEqual(e[0]["cik"], "0002007596")
        self.assertEqual({x["role"] for x in e}, {"Filer", "Reporting", "Issuer"})
    def test_latest_filters_company_role_and_dedupes(self):
        with mock.patch.object(feed, "fetch_type", side_effect=lambda t, p: feed.parse(ATOM) if t in ("8-K", "4") else []):
            got = feed.latest({"0002007596", "0001971213", "0001600353"})
        self.assertEqual({g["acc"] for g in got}, {"0002007596-26-000019", "0001600353-26-000008"})   # 'Reporting' person entry ignored
        self.assertEqual(len(got), 2)
    def test_latest_skips_seen(self):
        with mock.patch.object(feed, "fetch_type", side_effect=lambda t, p: feed.parse(ATOM) if t == "8-K" else []):
            self.assertEqual(feed.latest({"0002007596"}, seen_acc={"0002007596-26-000019"}), [])

class UniverseTests(unittest.TestCase):
    def test_parse_table_converts_class_shares(self):
        r = universe.parse_table(TABLE); self.assertEqual([x[0] for x in r], ["MMM", "BRK-B"]); self.assertEqual(r[0][2], "Industrials")

class BudgetTests(unittest.TestCase):
    def test_cap_blocks_calls(self):
        import tempfile, json, datetime as dt
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "u.json"); json.dump({dt.date.today().isoformat(): 5}, open(p, "w"))
            with mock.patch.object(llm, "USAGE", p), mock.patch.dict(os.environ, {"LLM_DAILY_CAP": "5"}):
                self.assertFalse(llm._budget())
            with mock.patch.object(llm, "USAGE", p), mock.patch.dict(os.environ, {"LLM_DAILY_CAP": "6"}):
                self.assertTrue(llm._budget()); self.assertFalse(llm._budget())     # 6th allowed, 7th blocked

if __name__ == "__main__": unittest.main()
