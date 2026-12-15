import unittest

from network_review import clauses, pair_features, repeat, role_match, snapshot

T1 = "2026-10-01T00:00:00Z"
T2 = "2026-10-02T00:00:00Z"
T3 = "2026-10-03T00:00:00Z"


class NetworkTests(unittest.TestCase):
    def setUp(self):
        self.a = dict(type="reviewed_name", key="A", role="sales", cik="1", acc="a", known=T1)
        self.b = self.a | dict(role="placement", cik="2", acc="b", known=T2)

    def test_no_future(self):
        self.assertFalse(pair_features([self.a, self.b], T1))

    def test_same_issuer(self):
        self.assertFalse(repeat([self.a, self.a | {"acc": "b"}], T2))

    def test_no_role_merger(self):
        r, = repeat([self.a, self.b], T2)
        self.assertEqual(r["issuers"], {"1": {"sales": ["a"]}, "2": {"placement": ["b"]}})

    def test_evidence_only_once(self):
        r, = repeat([self.b, self.a, self.a], T2)
        self.assertEqual(r["issuers"]["1"]["sales"], ["a"])

    def test_later_amendment(self):
        newer = self.b | dict(known=T3, acc="z")
        r, = pair_features([newer, self.a, self.b], T3)
        self.assertEqual((r["known"], r["first_sources"]), (T2, ["a", "b"]))

    def test_separate_roles(self):
        self.assertFalse(repeat([self.a, self.b | {"type": "single_filer_name"}], T2))

    def test_distinct_filers(self):
        self.assertFalse(repeat([self.a | {"key": "01/A"}, self.b | {"key": "02/A"}], T2))

    def test_pair_count(self):
        third = self.b | dict(cik="3", acc="c")
        self.assertEqual(len(pair_features([self.a, self.b, third], T2)), 3)

    def test_no_guessed_role(self):
        self.assertRaises(ValueError, role_match, "A sales agent",
                          ("A", "underwriter", "A sales agent"))

    def test_ambiguous_phrase(self):
        self.assertRaises(ValueError, role_match, "A sales agent A sales agent",
                          ("A", "sales", "A sales agent"))

    def test_reset_only(self):
        self.assertIsNone(clauses("lowest VWAP five consecutive trading days immediately "
                                  "preceding and five consecutive trading days immediately following"))

    def test_explicit_snapshot(self):
        t = ("The Event Market Price is US$2.50, effective. During the Share Combination "
             "Adjustment Period, certain holders exercised the warrants for cash and the "
             "Company issued 10 Class A ordinary shares. As of the date of this report, "
             "the Company has outstanding Ordinary Warrants to purchase up to approximately 90.")
        self.assertEqual(snapshot(t)["reported_remaining_approx"], 90)
        self.assertIsNone(snapshot(t)["current_remaining"])
        self.assertIsNone(snapshot(t.replace("exercised", "may exercise")))
