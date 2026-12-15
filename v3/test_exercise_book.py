import unittest

from exercise_book import replay, net_delivery
from terms_scan import latest, matches

START = "2026-01-01T00:00:00Z"
MID = "2026-01-02T00:00:00Z"
END = "2026-01-03T00:00:00Z"


class BookTests(unittest.TestCase):
    def setUp(self):
        common = dict(cik="I", lot="one", basis="pre", source="doc", **{"class": "A"})
        self.start = dict(common, effective=START, known=START, rights=100, zero_cap=500)
        self.event = dict(common, effective=MID, known=MID, locator="p2", id="e1",
                          kind="zero", used=10, issued=120, formula_verified=True)
        self.end = dict(common, effective=END, known=END, rights=90, complete=True)

    def test_zero(self):
        x = replay(self.start, [self.event], END)
        self.assertEqual(x["last_reconstructed_rights"], 90)
        self.assertEqual(x["documented_deliveries"], 120)
        self.assertIsNone(x["confirmed_rights"])
        self.assertIsNone(x["current_sellable"])

    def test_zero_cap(self):
        self.event["issued"] = 501
        self.assertRaises(ValueError, replay, self.start, [self.event], END)

    def test_joint_cap(self):
        second = self.event | dict(id="e2", locator="p3", effective=END, known=END, issued=400)
        self.assertRaises(ValueError, replay, self.start, [self.event, second], END)

    def test_no_formula(self):
        self.event["formula_verified"] = False
        self.assertRaises(ValueError, replay, self.start, [self.event], END)

    def test_standard(self):
        self.assertEqual(net_delivery(335000, "0.24", "1.20"), 268000)

    def test_no_rounding(self):
        self.event.update(kind="net", used=10, issued=6, strike="1", reference="3")
        self.assertRaises(ValueError, replay, self.start, [self.event], END)

    def test_net_extinguishes_gross(self):
        self.event.update(kind="net", used=10, issued=5, strike="1", reference="2")
        x = replay(self.start, [self.event], END, confirmation=self.end)
        self.assertEqual(x["confirmed_rights"], 90)

    def test_future_disclosure(self):
        self.event["known"] = "2026-01-04T00:00:00Z"
        self.assertRaises(ValueError, replay, self.start, [self.event], END)

    def test_duplicate(self):
        second = self.event | dict(id="e2", effective=END, known=END)
        self.assertRaises(ValueError, replay, self.start, [self.event, second], END)

    def test_replacement(self):
        e = self.event | dict(kind="replace", prior=100, new_rights=120,
                              supersedes_all=True, new_zero_cap=None)
        self.assertEqual(replay(self.start, [e], END)["last_reconstructed_rights"], 120)

    def test_wrong_class(self):
        self.event["class"] = "B"
        self.assertRaises(ValueError, replay, self.start, [self.event], END)

    def test_missing_float(self):
        self.assertIsNone(replay(self.start, [], END)["one_for_one_rights_over_float"])

    def test_float_ratio(self):
        x = replay(self.start, [self.event], END, confirmation=self.end,
                   float_row=self.end | dict(real_float=True, shares=180))
        self.assertEqual(x["one_for_one_rights_over_float"], "0.5")

    def test_wrong_basis(self):
        self.assertRaises(ValueError, replay, self.start, [self.event], END,
                          confirmation=self.end,
                          float_row=self.end | dict(real_float=True, shares=180, basis="post"))

    def test_effect_alone(self):
        flags = dict(registered=True, effective=True, issued=None, transferable=None,
                     unrestricted=None)
        x = replay(self.start, [], END, route=self.end | dict(flags=flags))
        self.assertEqual(x["reviewed_route"], "unknown")


class FilingTests(unittest.TestCase):
    def setUp(self):
        self.row = dict(cik="A", agreement="2026-01-01", closed="2026-01-02",
                        common_original=100, exercised_to_date=20,
                        asof="2026-01-03", filed="2026-01-05")

    def test_no_lookahead(self):
        self.assertEqual(latest([self.row], "2026-01-04"), [])

    def test_repeat(self):
        self.assertEqual(latest([self.row, self.row], "2026-01-06"), [self.row])

    def test_regression(self):
        r = self.row | dict(asof="2026-01-04", exercised_to_date=5)
        self.assertRaises(ValueError, latest, [r, self.row], "2026-01-06")

    def test_conflict(self):
        phrase = " Class A Ordinary Shares for each Warrant exercised without paying "
        self.assertTrue(matches("approximately 12" + phrase + "up to 500" + phrase)
                        ["conflicting_per_right"])
