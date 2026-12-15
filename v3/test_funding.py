import unittest

from funding import installment_review, route, warrant_receipt
from funding_scan import extract

COMMON = {
    "active": True,
    "capacity_checked": True,
    "restrictions_clear": True,
    "price_basis": True,
    "ownership_clear": True,
}
ATM = COMMON | {"prospectus": True, "agent": True}
LINE = COMMON | {
    "resale_effective": True,
    "prospectus": True,
    "notice": True,
    "volume": True,
    "threshold": True,
}
W = COMMON | {"exercisable": True, "cash_allowed": True, "holder_election": True}


def example(**kw):
    return route(100, "atm", gates=ATM, price=1, shares=100, **kw)


def sched():
    return [
        {
            "rule": "advanced",
            "values": {"date": "January 2, 2025", "amount": "80", "face": "100"},
        },
        {
            "rule": "schedule",
            "values": {
                "count": "4",
                "payment": "25.00",
                "start": "January 3, 2025",
                "end": "January 24, 2025",
            },
        },
    ]


class Funding(unittest.TestCase):
    def test_gross(self):
        r = example(fee="0.03")
        self.assertEqual((r["net"], r["shares_needed"], r["booked"]), ("97", 104, 0))

    def test_unverified(self):
        for k in LINE:
            self.assertEqual(
                route(100, "eloc", gates=LINE | {k: None}, price=1, shares=100)[
                    "status"
                ],
                "unverified",
            )

    def test_restriction(self):
        self.assertEqual(
            route(
                100,
                "eloc",
                gates=LINE | {"restrictions_clear": False},
                price=1,
                shares=100,
            )["status"],
            "blocked",
        )

    def test_missing(self):
        with self.assertRaises(ValueError):
            route(100, "atm", gates=COMMON, price=1, shares=100)

    def test_note(self):
        self.assertEqual(
            warrant_receipt(100, "0.12", cashless=True, by_note=True)["booked"], 0
        )

    def test_election(self):
        self.assertEqual(
            route(
                100, "warrant", gates=W | {"holder_election": None}, price=5, shares=100
            )["status"],
            "unverified",
        )

    def test_sweep(self):
        r = example(sweep="0.2", sweep_cap=10, principal_in_gap=False)
        self.assertEqual(
            (r["net"], r["shares_needed"], r["gap_after"]), ("90", 110, "10")
        )

    def test_overlap(self):
        r = example(sweep="0.2", sweep_cap=10, principal_in_gap=True)
        self.assertEqual(
            (r["net"], r["shares_needed"], r["gap_after"]), ("90", 100, "0")
        )

    def test_unknown_debt(self):
        with self.assertRaises(ValueError):
            example(sweep="0.2")

    def test_bad_rate(self):
        with self.assertRaises(ValueError):
            example(fee="1.00")

    def test_schedule(self):
        self.assertEqual(
            installment_review(sched() * 2, "2025-01-03")["premium_pct"], "25"
        )

    def test_future(self):
        self.assertIsNone(installment_review(sched(), "2025-01-01"))

    def test_conflict(self):
        a = sched()
        a[1]["values"]["payment"] = "24.99"
        self.assertIsNone(installment_review(a, "2025-01-03"))

    def test_distinct(self):
        a = sched()
        a[0]["values"]["face"] = "90"
        self.assertIsNone(installment_review(a + sched(), "2025-01-03"))

    def test_conditional(self):
        self.assertFalse(
            list(
                extract("The Company expects cash proceeds of approximately $100,000.")
            )
        )
