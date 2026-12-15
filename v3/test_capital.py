import unittest

from capital import capacity, float_bounds, roll, scenario
from capital_review import search


class CapitalTests(unittest.TestCase):
    anchor = dict(shares=1001, day="2026-01-01", basis="old", security="A", cik="1")
    split = dict(anchor, id="a", kind="split", old=10, new=1, basis="new")

    def test_rounding_unknown(self):
        self.assertIsNone(roll(self.anchor, [self.split])[-1]["shares"])

    def test_new_anchor(self):
        e = dict(self.split, id="b", kind="observed", shares=102)
        self.assertEqual(roll(self.anchor, [self.split, e])[-1]["shares"], 102)

    def test_no_add(self):
        for k in [
            "registered",
            "resale",
            "proposed",
            "effective",
            "warrant_granted",
            "split_proposed",
        ]:
            self.assertEqual(
                roll(self.anchor, [dict(self.anchor, id="a", kind=k)])[-1]["shares"],
                1001,
            )

    def test_reject(self):
        for e in [
            dict(self.split, cik="2"),
            dict(self.split, security="B"),
            dict(self.split, day="2025-01-01"),
            dict(self.split, basis="old"),
        ]:
            with self.assertRaises(ValueError):
                roll(self.anchor, [e])

    def test_issue(self):
        e = dict(self.anchor, id="a", kind="issued", shares=4)
        self.assertEqual(
            roll(self.anchor, [e, dict(e, id="b", kind="retired", shares=2)])[-1][
                "shares"
            ],
            1003,
        )
        with self.assertRaises(ValueError):
            roll(self.anchor, [e, e])

    def test_float(self):
        self.assertEqual(
            float_bounds(100, [("X", 30), ("X", 30)]), {"upper": 70, "estimate": None}
        )
        with self.assertRaises(ValueError):
            float_bounds(100, [("X", 30), ("X", 31)])

    def test_draws(self):
        self.assertIsNone(capacity("1", []))
        self.assertEqual(
            capacity("1", [("x", "0.2"), ("x", "0.2")], complete=True), "0.8"
        )
        with self.assertRaises(ValueError):
            capacity("1", [("x", "2")])

    def test_scenario(self):
        self.assertEqual(scenario(100, [("a", 25)])["post_share_pct"], 20)
        with self.assertRaises(ValueError):
            scenario(100, [("a", 2), ("a", 3)])

    def test_asof(self):
        t = "1,000 Class A ordinary shares outstanding as of December 8, 2026"
        self.assertEqual(next(search(t, "2026-12-09"))["shares"], 1000)
        self.assertFalse(list(search(t, "2026-12-07")))
        self.assertFalse(list(search("pro forma " + t, "2026-12-09")))


class CoverTests(unittest.TestCase):
    def test_multiple_mentions(self):
        from capital_review import exercise

        t = (
            "Up to 1,000 Shares of Common Stock This prospectus relates to (i) 1,000 shares of Common Stock issuable upon the exercise of Series A warrants. 2,000 shares of common stock outstanding as of December 2, 2026. 3,000 shares of Common Stock. "
            + ("x " * 150)
            + "3,000 shares of Common Stock assuming the full exercise of Series A warrants."
        )
        self.assertEqual(exercise(t, "2026-12-03")["if_all_exercised"], 3000)
        self.assertIsNone(
            exercise(t.replace("full exercise", "partial exercise"), "2026-12-03")
        )
