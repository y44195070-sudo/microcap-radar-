import unittest
from filing_queue import classify, version
from queue_ui import render,value


class FilingQueue(unittest.TestCase):
    def test_no_keyword_signal(self):
        for text in ["reverse stock split","may issue warrants","proposed share consolidation"]:
            self.assertEqual(classify("6-K",text)[0],"unmapped")

    def test_no_split_from_footnote(self):
        t="<transactionCode>A</transactionCode> award of 2,000 RSUs granted <rptOwnerName>Demo</rptOwnerName> reverse stock split"
        self.assertEqual(classify("4",t)[0],"award")

    def test_multiple_owners(self):
        t="<transactionCode>A</transactionCode> award of 2,000 RSUs granted <rptOwnerName>A</rptOwnerName><rptOwnerName>B</rptOwnerName>"
        self.assertEqual(classify("4",t)[0],"unmapped")

    def test_forms(self):
        self.assertEqual(classify("8-K","the repricing of certain warrants")[0],"unmapped")

    def test_pending_vote(self):
        t="to effect a reverse stock split not less than one-for-two and not more than one-for-ten"
        self.assertEqual(classify("DEF 14A",t)[0],"proposal")

    def test_wrong_series(self):
        t="the repricing of certain warrants up to 234 shares of the Company’s Common Stock issuable upon the exercise of Series B Common Warrants"
        self.assertEqual(classify("DEF 14A",t)[0],"unmapped")

    def test_conflicting_counts(self):
        t="relates to the offer and resale of up to an aggregate of {} shares selling stockholders "
        self.assertEqual(classify("S-1",t.format(100)+t.format(200))[0],"unmapped")

    def test_blocked_view(self):
        for k in ("failed","blocked"):
            r=dict(reports=[],queued=0,engine=version(),blocked=[],failed=[])
            r[k]=["DEMO"]
            with self.assertRaises(ValueError):
                render(r)

    def test_stale_view(self):
        with self.assertRaises(ValueError):
            render(dict(engine="old",reports=[]))

    def test_escape(self):
        self.assertEqual(value("owner","<img>"),"&lt;img&gt;")
