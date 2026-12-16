from unittest import TestCase
from alert_replay import dispatch, run, transition

A = dict(cik="1",topic="split/a",state="approved",source="a",
         known="2026-10-01T00:00:00Z",values={"limit":20})
B = dict(A,state="scheduled",source="b",values={"ratio":10})
C = dict(A,state="cancelled",source="c",values={})


class Alerts(TestCase):
    def test_cancel(self):
        r=dispatch([C,B,A])
        self.assertEqual([x["state"] for x in r["alerts"]],["approved","scheduled","cancelled"])

    def test_abandon(self):
        self.assertEqual(transition("approved","cancelled"),"replace")

    def test_no_orphan_cancel(self):
        self.assertEqual(dispatch([C])["held"],[C])

    def test_no_cancel_after_trading(self):
        self.assertEqual(dispatch([dict(B,state="trading"),C])["held"],[C])

    def test_no_silent_ratio_change(self):
        self.assertTrue(dispatch([B,dict(B,source="c",values={"ratio":11})])["held"])

    def test_repeat(self):
        self.assertEqual(len(dispatch([A,dict(A,source="b")])["alerts"]),1)

    def test_replay(self):
        self.assertEqual(dispatch([A,B],dispatch([A,B])["seen"])["alerts"],[])

    def test_increment(self):
        self.assertEqual(dispatch([A,B],dispatch([A])["seen"])["alerts"][0]["prior"],"a")

    def test_separate(self):
        self.assertEqual(len(dispatch([A,dict(A,cik="2"),dict(A,topic="split/b")])["alerts"]),3)

    def test_review(self):
        self.assertFalse(dispatch([dict(A,state="review")])["seen"])

    def test_missing_base(self):
        for state in ("cancel","amend"):
            self.assertTrue(dispatch([dict(A,topic="loan",state=state)])["held"])

    def test_ambiguous_issue(self):
        x=dict(A,topic="loan",state="issue")
        self.assertTrue(dispatch([x,dict(x,source="b",values={})])["held"])

    def test_config(self):
        with self.assertRaises(ValueError):
            run(b"{}",A["known"])
