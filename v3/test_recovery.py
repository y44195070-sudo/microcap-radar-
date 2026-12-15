import unittest

from financial_recovery import choose, direct, followups, tagged
from recovery_scan import overlay

D = "2026-12-14"
A = {
    "start": "2026-01-01",
    "end": "2026-09-30",
    "acc": "A",
    "part": 1,
    "method": "tag_and_table",
    "filed": "2026-11-01",
    "unit": "USD",
    "cash": 10,
    "operating": -20,
}
TABLE = "Balance sheets (Amounts in thousands RMB) June 30, 2026 RMB RMB US$ Assets Current assets: Cash 2,000 1,234 178 Statements of cash flows (Amounts in thousands RMB) For the six-months ended June 30, 2025 2026 RMB RMB US$ Net cash used in operating activities (1,234 ) (3,456 ) (500 )"


def row(tag, unit="USD", value=1000):
    event = {"accn": "A", "filed": A["filed"], "end": A["end"], "val": value}
    return {tag: {"units": {unit: [event]}}}


def candidate(unit="USD"):
    vals = row("Cash") | row("NetCashProvidedByUsedInOperatingActivities", unit, -3000)
    vals["NetCashProvidedByUsedInOperatingActivities"]["units"][unit][0]["start"] = A[
        "start"
    ]
    return tagged(
        "Current assets Cash $ 1,000 Net cash used in operating activities (3,000 )",
        vals,
        "A",
        A["filed"],
    )


class TestRecovery(unittest.TestCase):
    def test_currency(self):
        self.assertEqual(candidate()[0]["cash"], 1000)
        self.assertEqual(candidate("EUR"), [])

    def test_duplicates(self):
        self.assertIsNotNone(choose([A, A], D))
        self.assertIsNone(choose([A, A | {"cash": 11}], D))

    def test_units(self):
        self.assertEqual(
            choose([A, A | {"unit": "CNY", "cash": 70, "operating": -140}], D)["unit"],
            "CNY",
        )

    def test_conflict(self):
        self.assertIsNone(
            choose([A, A | {"unit": "CNY", "cash": 70, "operating": -105}], D)
        )

    def test_dates(self):
        with self.assertRaises(ValueError):
            choose([A], "2026-10-30")

    def test_later(self):
        self.assertIsNone(choose([A, A | {"acc": "B"}], D))

    def test_ambiguous_scope(self):
        self.assertIsNone(choose([A, A | {"part": 2}], D))

    def test_scale(self):
        (r,) = direct(TABLE, "6-K")
        self.assertEqual(
            (r["cash"], r["operating"], r["unit"]), (1234000, -3456000, "CNY")
        )

    def test_shifted_year(self):
        self.assertFalse(direct(TABLE.replace("2025 2026", "2024 2025"), "6-K"))

    def test_mixed_scale(self):
        self.assertFalse(direct(TABLE.replace("thousands", "Renminbi", 1), "6-K"))

    def test_sign(self):
        self.assertFalse(direct(TABLE.replace("(3,456 )", "3,456"), "6-K"))

    def test_combined(self):
        self.assertFalse(tagged("Cash and restricted cash 1,000", row("Cash"), "A", D))

    def test_old(self):
        self.assertTrue(choose([A], "2027-02-01")["history"]["over_120d"])

    def test_no_regression(self):
        old = {"cash": {"end": "2026-10-31"}}
        self.assertIs(overlay(old, A), old)

    def test_no_book(self):
        s = "On October 1, 2026, the Company completed a public offering and received gross proceeds of approximately $1.0 million"
        self.assertIsNone(followups(s, A["end"], D)[0]["net_cash"])
        self.assertFalse(followups(s, A["end"], A["end"]))

    def test_repeat(self):
        s = "On October 1, 2026, the Company completed a public offering and received gross proceeds of approximately $1.0 million"
        (hit,) = followups(s + " " + s, A["end"], D)
        self.assertEqual(len(hit["offsets"]), 2)
