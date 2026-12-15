import unittest

from supply import closing, conversion, facility, put_price, restriction, supply_state
from supply_scan import checkpoints, extract


class SupplyTests(unittest.TestCase):
    def test_net(self):
        self.assertIsNone(facility("100", net="40")["nominal_estimate"])

    def test_closed(self):
        self.assertEqual(facility(status="exhausted")["reported"], "0")
        with self.assertRaises(ValueError):
            facility("10", "9", status="exhausted")

    def test_suspended(self):
        x = facility("100", "40", status="suspended")
        self.assertEqual(x["nominal_estimate"], "60")
        self.assertIsNone(x["current_available"])

    def test_conflict(self):
        with self.assertRaises(ValueError):
            facility("100", "5", "94")
        self.assertEqual(facility("100", "5", "94", rounded=True)["reported"], "94")

    def test_convert(self):
        for low, price in [("1", "1"), ("5", "4"), ("3", "2.55")]:
            self.assertEqual(conversion(100, 4, "0.85", [5, low, 6], 1)["price"], price)

    def test_missing(self):
        self.assertIsNone(conversion(100, 4, "0.85", [], None)["shares"])
        self.assertEqual(conversion(100, 4, "0.85", [], None, paid=True)["shares"], 0)

    def test_put(self):
        self.assertIsNone(put_price([], [], closed=False))
        self.assertEqual(put_price([5, 1, 2, 3, 4], [1], closed=True), "0.95")
        self.assertEqual(put_price([5, 1, 2, 3, 4], [4], closed=True), "1.90")

    def test_prepaid(self):
        self.assertEqual(closing(20, 15, 8, 28)["other_issued"], 5)
        with self.assertRaises(ValueError):
            closing(20, 15, 8, 43)

    def test_route(self):
        kwargs = dict(
            registered=True,
            effective=True,
            issued=True,
            transferable=True,
            unrestricted=None,
        )
        self.assertEqual(supply_state(**kwargs), "unknown")
        kwargs["unrestricted"] = False
        self.assertEqual(supply_state(**kwargs), "blocked_on_reviewed_route")

    def test_unlock(self):
        self.assertEqual(
            restriction("2026-11-20", 60, "issuer")["calendar_checkpoint"], "2027-01-19"
        )
        self.assertIsNone(restriction(None, 60, "issuer")["unlocked"])
        self.assertFalse(checkpoints([{"days": 60, "rule": "insider_lock"}]))

    def test_scale(self):
        t = "in thousands. approximately $5,000 of remaining capacity under its Equity Subscription Agreement subject to the filing and effectiveness"
        self.assertTrue(next(extract(t, "2026-10-01"))["scale_review"])


class BalanceTests(unittest.TestCase):
    def test_security(self):
        from balances import observe

        t = "As of July 1, 2026, we have sold an aggregate of 10 shares of our Series D Preferred Stock pursuant to the ATM Sales Agreement for gross proceeds of $123.00. Therefore, as of the date of this Supplement, we may sell shares of our Series D Preferred Stock for aggregate gross proceeds of $456.00."
        self.assertEqual(next(observe(t))["reported"], "456.00")
        self.assertFalse(list(observe(t.replace("Series D", "Series A", 1))))

    def test_gross(self):
        from balances import observe

        t = "Through July 2, 2026, the Company sold 100 shares of its common stock under the ATM Offering and received $800 in net proceeds."
        self.assertIsNone(next(observe(t))["gross"])
