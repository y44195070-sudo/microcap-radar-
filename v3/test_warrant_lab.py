import unittest

from warrant_lab import adjust, cashless, combination_window, scan


class WarrantTests(unittest.TestCase):
    days = ["2026-01-" + d for d in "05 06 07 08 09 12 13 14 15 16 20".split()]

    def model(self, price="1", **kwargs):
        opts = {"mechanism": "issuance", "floor": "none", "triggered": True} | kwargs
        return adjust(100, "4", price, **opts)

    def test_link(self):
        self.assertEqual(self.model()["underlying"], "400")
        self.assertEqual(self.model()["full_cash_gross"], "400")

    def test_fixed(self):
        self.assertEqual(self.model(mechanism="fixed")["strike"], "4")

    def test_price_only(self):
        self.assertEqual(self.model(price_only=True)["full_cash_gross"], "100")

    def test_floor(self):
        self.assertEqual(self.model(floor="2")["share_factor"], "2")
        self.assertEqual(self.model(floor=None), {"status": "unknown_floor"})

    def test_spot(self):
        self.assertEqual(self.model(triggered=False)["strike"], "4")

    def test_up(self):
        self.assertEqual(self.model("6")["strike"], "4")

    def test_negative(self):
        for x in [0, False, -1, "NaN", "Infinity", 0.2]:
            with self.assertRaises(ValueError):
                self.model(x)

    def test_net(self):
        self.assertEqual(
            cashless(4, "0.24", "0.48"), {"net_shares": "2", "issuer_gross": "0"}
        )
        self.assertEqual(cashless(4, "0.24", "0.20")["net_shares"], "0")

    def test_window(self):
        d = self.days
        quotes = dict.fromkeys(d, "5")
        quotes[d[5]] = "2"
        self.assertEqual(combination_window(d, quotes, cutoff=d[-1]), "2")
        self.assertEqual(combination_window(d, quotes, cutoff=d[4], exercise=d[5]), "5")
        with self.assertRaises(ValueError):
            combination_window(d, quotes, cutoff=d[4])
        with self.assertRaises(ValueError):
            combination_window(d, {}, cutoff=d[-1])
        with self.assertRaises(ValueError):
            combination_window(d[:-1], quotes, cutoff=d[-1])

    def test_gap(self):
        self.assertIn(
            "floor_gap",
            [r["rule"] for r in scan("$[●] and (ii) 20% of the closing bid price")],
        )
