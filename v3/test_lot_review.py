import unittest

from lot_review import diluted_range, economics, key, price_rows
from price_protection import settlement


class Tests(unittest.TestCase):
    def test_names(self):
        self.assertNotEqual(
            key(dict(owner_cik="1", name="A")), key(dict(owner_cik=None, name="A"))
        )
        self.assertEqual(
            key(dict(owner_cik="1", name="A")),
            key(dict(owner_cik="0000000001", name="B")),
        )

    def test_range(self):
        self.assertEqual(
            diluted_range(50, dict(lower=0, upper=200)), dict(min_pct=25, max_pct=None)
        )
        with self.assertRaises(ValueError):
            diluted_range(5, dict(lower=2, upper=1))

    def test_pnl(self):
        r = economics("100", "1.05", ["1.05", "0.95"])
        self.assertEqual(r["conditional_pnl"]["0.95"], "-10.00")
        self.assertIsNone(r["position_cost"])
        with self.assertRaises(ValueError):
            economics("10", "0", [])

    def test_table(self):
        self.assertEqual(
            price_rows(
                b"<x><nonDerivativeTable><nonDerivativeTransaction><transactionAmounts><transactionPricePerShare><value>0.601</value></transactionPricePerShare></transactionAmounts></nonDerivativeTransaction></nonDerivativeTable></x>"
            ),
            ["0.601"],
        )

    def model(self, issued=20, **kw):
        s = dict(
            basis="A",
            day="2026-01-02",
            known="2026-01-03T00:00:00Z",
            acc="a",
            contract="pipe",
        )
        return settlement(
            500,
            100,
            20,
            20,
            issued,
            anchor=dict(
                basis="A", day=s["day"], ordinary=400, span=dict(lower=0, upper=300)
            ),
            terms=s,
            notice=s,
            filing=s | kw,
            cutoff=s["known"],
        )

    def test_ceiling(self):
        self.assertEqual(self.model()["unused_adjustment_ceiling"], 0)
        self.assertEqual(self.model(0)["tranche_shares"], 100)
        with self.assertRaises(ValueError):
            self.model(21)

    def test_identity(self):
        for k in [
            dict(basis="B"),
            dict(contract="other"),
            dict(known="2026-01-04T00:00:00Z"),
        ]:
            with self.assertRaises(ValueError):
                self.model(**k)
