from unittest import TestCase
from followup import history, extract, run

NOW = "2026-12-14T23:59:59Z"
DOC = dict(cik="1",symbol="TEST",accepted=NOW,acc="a")
TEXT = ("On October 1, 2026, the Company received a letter from Nasdaq confirming "
        "that the Company regained compliance with the minimum bid price requirement.")
R = extract(DOC,TEXT)[0]


class Followup(TestCase):
    def test_future(self):
        self.assertFalse(history([R],"2026-12-15T08:59:58+09:00")["audit"])

    def test_negation(self):
        self.assertFalse(extract(DOC,TEXT.replace("regained","has not regained")))

    def test_claim(self):
        x = extract(DOC,"the Company believes that it has regained compliance with the stockholders’ equity requirement")
        self.assertEqual(history(x,NOW)["audit"][0]["action"],"review")

    def test_repeated_text(self):
        self.assertEqual(len(extract(DOC,TEXT*2)),1)

    def test_repeated_notice(self):
        self.assertEqual(history([R,dict(R,source="b")],NOW)["audit"][1]["action"],"repeat")

    def test_late_history(self):
        old = dict(R,source="z",event="2026-09-01")
        self.assertEqual(history([old,R],NOW)["active"],[R])

    def test_conflict(self):
        result = history([R,dict(R,source="b",state="initial_window")],NOW)
        self.assertFalse(result["active"])
        self.assertTrue(result["blocked"])

    def test_new_evidence(self):
        new = dict(R,event="2026-11-02",source="z")
        rows = [new,dict(R,source="b",state="initial_window"),R]
        self.assertEqual(history(rows,NOW)["active"],[new])

    def test_separation(self):
        self.assertEqual(len(history([R,dict(R,cik="2"),dict(R,topic="other")],NOW)["active"]),3)

    def test_conditional(self):
        self.assertEqual(history([R,dict(R,source="b",state="possible_only")],NOW)["active"],[R])

    def test_authorization(self):
        x = dict(R,event=None,state="authorized",limit=20)
        self.assertFalse(history([x],NOW)["active"])

    def test_bad_dates(self):
        for x in [dict(R,event="2027-01-01"),dict(R,due="2026-09-01")]:
            self.assertFalse(history([x],NOW)["active"])

    def test_manifest(self):
        with self.assertRaises(ValueError):
            run(b"{}",NOW)
