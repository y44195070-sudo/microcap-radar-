import unittest

from dilution import compare, roll
from split_scan import extract, parts, reconcile

A = "2025-01-01T00:00:00Z"
B = "2025-02-01T00:00:00Z"
C = "2025-03-01T00:00:00Z"
D = "2025-04-01T00:00:00Z"
O = {
    "kind": "warrant",
    "lot": "issuer/tranche",
    "basis": "old",
    "source": "fixture",
    "asof": A,
    "known": A,
    "price": "2",
    "balance": 100,
}
E = {
    "lot": O["lot"],
    "basis": "old",
    "source": "fixture",
    "id": "1",
    "effective": B,
    "known": B,
}
S = E | {"action": "split", "old_per_new": 25, "new_basis": "new", "proportional": True}
R = E | {
    "action": "reset",
    "trigger": "issuance",
    "confirmed": True,
    "reference": "0.25",
    "floor": "0.50",
    "rule": "preserve_cash",
}
X = E | {"action": "exercise", "used": 100, "shares_issued": 95}


class TestRoll(unittest.TestCase):
    def test_split(self):
        r = roll(O, [S], C)
        self.assertEqual((r["remaining"], r["price"]), ("4", "50"))

    def test_post_split_reset(self):
        r = roll(
            O,
            [
                S,
                R
                | {
                    "id": "2",
                    "effective": C,
                    "known": C,
                    "basis": "new",
                    "reference": "25",
                    "trigger": "combination",
                },
            ],
            D,
        )
        self.assertEqual(r["remaining"], "8")

    def test_price_only(self):
        self.assertEqual(roll(O, [R | {"rule": "price_only"}], C)["remaining"], "100")

    def test_floor(self):
        self.assertEqual(roll(O, [R], C)["remaining"], "400")

    def test_not_triggered(self):
        for patch in (
            {"confirmed": False},
            {"trigger": "spot"},
            {"floor": None},
            {"known": D},
            {"effective": D},
            {"source": ""},
            {"lot": "other"},
        ):
            with self.assertRaises(ValueError):
                roll(O, [R | patch], C)

    def test_conflicts(self):
        for patch in ({"id": "2"}, {"basis": "new"}):
            with self.assertRaises(ValueError):
                roll(O, [S, R | {"effective": C} | patch], D)

    def test_cashless(self):
        self.assertEqual(roll(O | {"price": None}, [X], C)["remaining"], "0")

    def test_overdraw(self):
        for e in (
            X | {"used": 101},
            X | {"shares_issued": 101},
            S | {"proportional": False},
            S | {"new_basis": "old"},
        ):
            with self.assertRaises(ValueError):
                roll(O, [e], C)

    def test_note(self):
        r = roll(
            O | {"kind": "note"},
            [E | {"action": "convert", "used": 40, "shares_issued": 20}],
            C,
        )
        self.assertEqual((r["remaining"], r["theoretical_shares"]), ("60", "30"))

    def test_note_split(self):
        r = roll(O | {"kind": "note"}, [S], C)
        self.assertEqual((r["remaining"], r["theoretical_shares"]), ("100", "2"))

    def test_note_payoff(self):
        self.assertEqual(
            roll(O | {"kind": "note"}, [E | {"action": "repay", "used": 100}], C)[
                "remaining"
            ],
            "0",
        )

    def test_no_reuse(self):
        with self.assertRaises(ValueError):
            roll(O, [X, R | {"id": "2", "effective": C}], D)

    def test_rounding(self):
        self.assertTrue(compare([19, 19], [1, 1], 10)["matches_component_floor"])
        self.assertFalse(compare([19, 19], [1, 2], 10)["matches_component_floor"])

    def test_unbalanced(self):
        self.assertIsNone(
            parts("(i) 100 shares of common stock (ii) 10 shares of common stock", 120)
        )

    def test_approval(self):
        self.assertFalse(
            extract(
                "Authority to effectuate a 1-for-25 reverse stock split", "2025-01-01"
            )
        )

    def test_unknown(self):
        x = {
            "acc": "x",
            "shares": 100,
            "components": [90, 10],
            "hits": [],
            "filed": "2025-01-01",
        }
        self.assertEqual(
            reconcile([x, x | {"acc": "y", "shares": 10}])[0]["status"], "review"
        )
