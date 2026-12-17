import unittest
from update_feed import trust, classify, merge, version


class UpdateTests(unittest.TestCase):
    def setUp(self):
        self.text=("Subject to Completion by the WeShop Community Trust of up to 12,500,000 Class A ordinary shares "
                   "one-for-one basis upon transfer redemption of their WePoints "
                   "we will not receive any proceeds from the transfer")
        self.fees=("Other 12,500,000 $ 1.00 $ 12,500,000.00 "
                   "Estimated solely for the purpose of calculating the registration fee")
        self.base=dict(engine=version(),start="2026-12-14",end="2026-12-15",failed=[],blocked=[],
                       reports=[],queued=0)
        self.inventory=dict(complete=True,reports=[],queued=0,start="2026-12-14",
                            end="2026-12-16",last_index="2026-12-16T08:00:00Z")

    def test_repeat_registration(self):
        values,_=trust(self.text+" "+self.text,self.fees)
        self.assertEqual(values["registered"],"12,500,000")
        self.assertNotIn("price",values)

    def test_conflicts(self):
        for text,fees in [(self.text+" "+self.text.replace("12,500","15,500"),self.fees),
                          (self.text,self.fees.replace("1.00","2.00")),
                          (self.text.replace("not receive","receive"),self.fees)]:
            with self.assertRaises(ValueError):
                trust(text,fees)

    def test_tender_not_final(self):
        t="being filed solely to add Exhibit (a)(5)(H) to Item 12 information in the Schedule TO remains unchanged"
        self.assertEqual(classify("SC TO-I/A",t,lambda k:"Exhibit (a)(5)(H)")[0],"exhibits")
        with self.assertRaises(ValueError):
            classify("SC TO-I/A",t,lambda k:"Exhibit (a)(5)(G)")

    def test_ambiguous(self):
        for form,text in [("DEFA14A","Proposal Nos. 5, 6 and 7 will not be presented or voted upon"),
                          ("6-K","Minimum Bid Price Requirement"),("6-K","suspending trading")]:
            with self.assertRaises(ValueError):
                classify(form,text,None)

    def test_stale(self):
        with self.assertRaises(ValueError):
            merge(dict(self.base,observed="2026-12-16T09:00:00Z"),self.inventory,None)

    def test_missing(self):
        prior=dict(self.base,reports=[dict(source="a",cik="A",filed="2026-12-14")],queued=1)
        with self.assertRaisesRegex(ValueError,"missing previous"):
            merge(prior,self.inventory,None)

    def test_older_history(self):
        r=dict(source="a",cik="A",filed="2026-12-14",known="2026-12-14T15:00:00Z",
               symbol="T",kind="trust",delta=True)
        prior=dict(self.base,reports=[r],queued=1)
        result=merge(prior,dict(self.inventory,start="2026-12-15"),None)
        self.assertFalse(result["reports"][0]["delta"])
        self.assertEqual(result["issuer_timeline"]["T"]["trust"],["a"])
