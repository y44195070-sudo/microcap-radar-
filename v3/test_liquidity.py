import unittest

from liquidity import bridge, quarter, runway, warrant_case
from liquidity_scan import TOTAL, balances, context

T = "2025-03-15T00:00:00Z"
A = {"known": T, "issuer": "example", "unit": "USD", "source": "fixture"}
B = A | {"end": "2024-12-31", "cash": 120, "burn": "20"}
E = A | {
    "type": "net_funding",
    "amount": 60,
    "settled": True,
    "id": "sale",
    "through": "2025-01-31",
}
D = A | {
    "type": "principal_due",
    "amount": 100,
    "confirmed": True,
    "id": "debt",
    "day": "2025-06-30",
}
C = {
    "acc": "a",
    "filed": "2025-02-01",
    "end": "2024-12-31",
    "unit": "USD",
    "pointer": ["us-gaap"],
    "value": 100,
}


def bal(total):
    return balances(
        {
            "us-gaap": {
                k: {
                    "units": {
                        "USD": [
                            {
                                "accn": "a",
                                "filed": C["filed"],
                                "end": C["end"],
                                "val": v,
                            }
                        ]
                    }
                }
                for k, v in [
                    (TOTAL, total),
                    ("RestrictedCash", 20),
                    ("RestrictedCashAndCashEquivalents", 20),
                ]
            }
        },
        C,
    )[1]


def hist(c, f=-487):
    return runway(c, f, 365, "2024-12-31", "2025-05-01")


class TestLiquidity(unittest.TestCase):
    def test_thresholds(self):
        for n, k in [(5, "under_6"), (6, "6_to_12"), (12, "12_plus")]:
            self.assertEqual(
                runway(n * 487, -365 * 16, 365, "2025-01-01", "2025-01-01")["band"], k
            )

    def test_positive(self):
        for f in [0, 100]:
            self.assertIsNone(hist(20, f)["months"])

    def test_zero(self):
        self.assertEqual(hist(0)["months"], "0")

    def test_stale(self):
        self.assertTrue(hist(20)["over_120d"])

    def test_negative(self):
        with self.assertRaises(ValueError):
            hist(-1)

    def test_restricted(self):
        self.assertEqual(bal(120), "reconciled")

    def test_mismatch(self):
        self.assertEqual(bal(119), "conflict")

    def test_quarter(self):
        cf = {
            "start": "2024-01-01",
            "end": "2024-09-30",
            "days": 274,
            "value": -500,
            "filed": "2024-11-01",
            "pointer": ["a", "b", "USD", 0],
        }
        item = {
            "start": "2024-01-01",
            "end": "2024-06-30",
            "val": -420,
            "accn": "a",
            "filed": "2024-08-01",
        }
        self.assertEqual(quarter(cf, [item], {"a": item})["value"], "-80")
        self.assertIsNone(quarter(cf, [item, item | {"val": -410}], {"a": item}))
        self.assertIsNone(quarter(cf, [item | {"start": "2024-01-02"}], {"a": item}))

    def test_net(self):
        r = bridge(
            B, [E, E | {"type": "cash_payment", "amount": 10, "id": "payment"}], [D], T
        )
        self.assertEqual(r["scenario_gap"], "50")
        self.assertIsNone(r["current_cash"])

    def test_later(self):
        self.assertEqual(
            bridge(B, [], [D | {"day": "2025-07-01"}], T)["reviewed_principal"], "0"
        )

    def test_duplicate(self):
        with self.assertRaises(ValueError):
            bridge(B, [E, E], [], T)

    def test_scope(self):
        for p in [
            {"unit": "EUR"},
            {"issuer": "other"},
            {"known": "2025-04-01T00:00:00Z"},
            {"through": B["end"]},
            {"settled": False},
            {"type": "shelf"},
            {"source": ""},
        ]:
            with self.assertRaises(ValueError):
                bridge(B, [E | p], [], T)

    def test_outside_horizon(self):
        with self.assertRaises(ValueError):
            bridge(B, [E | {"through": "2025-02-01"}], [], T, 1)

    def test_warrant(self):
        self.assertEqual(warrant_case(100, 10, 5, cash_permitted=True)["booked"], 0)
        self.assertEqual(
            warrant_case(100, 10, 5, cash_permitted=False)["conditional_gap"], "100"
        )

    def test_negated(self):
        self.assertEqual(
            [
                x["rule"]
                for x in context(
                    "Management concluded that substantial doubt about continued operations was not raised."
                )
            ],
            ["not_raised"],
        )

    def test_evaluation(self):
        self.assertFalse(
            context("We evaluated whether conditions raise substantial doubt.")
        )
