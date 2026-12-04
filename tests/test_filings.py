import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import filings as F

SNOW = ("On November 27, 2026, Brian Robins notified Snowflake Inc. that he would step down as the Company’s Chief Financial Officer, "
        "effective December 1, 2026. Brad Floering was appointed to succeed Mr. Robins as the Company’s new Chief Financial Officer.")
FORM4 = """<ownershipDocument><reportingOwner><reportingOwnerId><rptOwnerName>Jane Doe</rptOwnerName></reportingOwnerId>
<reportingOwnerRelationship><isOfficer>1</isOfficer><officerTitle>Chief Executive Officer</officerTitle></reportingOwnerRelationship></reportingOwner>
<nonDerivativeTable>
<nonDerivativeTransaction><transactionCoding><transactionCode>P</transactionCode></transactionCoding><transactionAmounts>
<transactionShares><value>10000</value></transactionShares><transactionPricePerShare><value>50</value></transactionPricePerShare>
<transactionAcquiredDisposedCode><value>A</value></transactionAcquiredDisposedCode></transactionAmounts></nonDerivativeTransaction>
<nonDerivativeTransaction><transactionCoding><transactionCode>M</transactionCode></transactionCoding><transactionAmounts>
<transactionShares><value>999999</value></transactionShares><transactionPricePerShare><value>10</value></transactionPricePerShare>
<transactionAcquiredDisposedCode><value>A</value></transactionAcquiredDisposedCode></transactionAmounts></nonDerivativeTransaction>
</nonDerivativeTable></ownershipDocument>"""

class FilingTests(unittest.TestCase):
    def test_cfo_change_is_urgent(self):
        k = F.classify_502(SNOW); self.assertTrue(k["urgent"]); self.assertIn("CFO", k["titles"]); self.assertIn("Αλλαγή", k["label"])
    def test_vice_president_not_urgent(self):
        k = F.classify_502("John Smith was appointed Senior Vice President of Finance.")
        self.assertFalse(k["urgent"])
    def test_departure_and_appointment(self):
        self.assertIn("Αποχώρηση", F.classify_502("The Chief Operating Officer resigned effective immediately.")["label"])
        self.assertIn("Νέο", F.classify_502("The Board appointed Mary Jones as Chief Executive Officer.")["label"])
    def test_compensation_only_not_urgent(self):
        self.assertFalse(F.classify_502("The Compensation Committee approved a bonus for the Chief Executive Officer.")["urgent"])
    def test_item_section(self):
        txt = "Item 5.02 Departure of Directors. " + SNOW + " Item 9.01 Financial Statements. exhibits"
        s = F.item_section(txt, "5.02"); self.assertIn("Robins", s); self.assertNotIn("Financial Statements", s)
    def test_form4_only_open_market_buys_count(self):
        tr = F.parse_form4(FORM4); self.assertEqual(len(tr), 2)
        big = F.big_trades(tr, 100_000, 10_000_000)
        self.assertEqual(len(big), 1); self.assertEqual(big[0]["code"], "P"); self.assertAlmostEqual(big[0]["value"], 500_000)
        self.assertIn("Chief Executive Officer", big[0]["role"])
    def test_small_buy_ignored(self):
        self.assertEqual(F.big_trades(F.parse_form4(FORM4), 1_000_000, 10_000_000), [])
    def test_bad_xml(self): self.assertEqual(F.parse_form4("<broken"), [])
    def test_format(self):
        t = F.format_event(dict(label="🚪 Αποχώρηση στελέχους", sym="X", date="2026-12-01", snippet="abc", url="http://u", titles=["CFO"]))
        self.assertIn("X", t); self.assertIn("http://u", t); self.assertIn("CFO", t)

if __name__ == "__main__": unittest.main()


def test_board_only_and_financing_not_urgent():
    r = filings.classify_502("The Board appointed James Becker, former Chief Executive Officer and Chief Operating Officer of Acme Corp, as a member of the Board of Directors of the Company.")
    assert not r["urgent"]
    assert not filings.MA_STRONG.search("The Company entered into agreements to terminate certain warrants relating to its convertible notes.")
    assert filings.MA_STRONG.search("The Company entered into an Agreement and Plan of Merger with Built Brands.")
    assert filings.classify_502("Melissa Schaeffer will resign as Chief Financial Officer effective December 31, 2026.")["urgent"]
