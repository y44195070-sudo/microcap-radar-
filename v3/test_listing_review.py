from unittest import TestCase
from listing_review import review, maturity, run

NOW = "2026-12-14T23:59:59Z"
ROW = dict(cik="1", market="Nasdaq", rule="bid", source="fixture", known=NOW,
           status="notice", deadline="2026-12-07")


class Listing(TestCase):
    def test_late_news(self):
        self.assertEqual(review([ROW], "2026-12-15T00:00:00+09:00"), [])

    def test_separate_rules(self):
        close = dict(ROW,status="closed")
        issue = dict(ROW,rule="public_value")
        a,b = review([close,issue], NOW)
        self.assertIsNone(a["days"])
        self.assertEqual((b["days"],b["status"]),(-7,"notice"))
        self.assertFalse(b["split_can_change_metric_directly"])

    def test_separate_issuers_and_markets(self):
        self.assertEqual(len(review([ROW,dict(ROW,cik="2"),dict(ROW,market="NYSE")],NOW)),3)

    def test_deadline_unavailable(self):
        self.assertIsNone(review([dict(ROW,deadline=None)],NOW)[0]["days"])

    def test_same_day(self):
        self.assertEqual(review([dict(ROW,deadline="2026-12-14")],NOW)[0]["days"],0)

    def test_order_and_duplicates(self):
        old = dict(ROW,known="2026-12-01T00:00:00Z",status="closed")
        self.assertEqual(review([ROW,old,ROW],NOW),review([ROW],NOW))

    def test_ambiguous(self):
        with self.assertRaises(ValueError):
            review([ROW,dict(ROW,status="closed")],NOW)

    def test_bad_evidence(self):
        for item in [dict(source=""),dict(status="ok"),dict(rule="unknown")]:
            with self.assertRaises(ValueError):
                review([dict(ROW,**item)],NOW)

    def test_nine_condition_pairs(self):
        a,b = "2027-02-05","2027-05-05"
        states = [True, False, None]
        self.assertEqual([[maturity(a,b,x,y) for y in states] for x in states],
                         [[a,b,None],[a,a,a],[a,None,None]])

    def test_types(self):
        with self.assertRaises(ValueError):
            maturity("2027-02-01","2027-05-01",1,False)

    def test_replaced_config(self):
        with self.assertRaises(ValueError):
            run(b"{}")
