import unittest

from execution_review import amount, cues, evaluate, unique


class ExecutionTests(unittest.TestCase):
    def setUp(self):
        self.days = {"agreement": "2026-01-01"}
        self.c = {"agreement": "On January 1, 2026, Test entered into a purchase agreement."}
        self.n = {}

    def run_case(self):
        return evaluate(" ".join(self.c.values()),
                        dict(kind="purchase_agreement", dates=self.days,
                             clauses=self.c, numbers=self.n), "2026-02-01")

    def series(self):
        self.c = dict(agreement="On January 1, 3, and 5, 2026, Test entered into three securities purchase agreements.",
                      close="The offerings closed on January 2, 4, and 6, 2026, respectively.")
        self.days["close"] = "2026-01-02"

    def test_no_inference(self):
        row = self.run_case()
        for k in ("receipt_reported", "issuance_reported", "close_reported", "current_resale"):
            self.assertIsNone(row[k])

    def test_closing_without_receipt(self):
        self.series()
        r = self.run_case()
        self.assertTrue(r["close_reported"])
        self.assertIsNone(r["receipt_reported"])

    def test_mispaired_dates(self):
        self.series()
        self.days["close"] = "2026-01-04"
        self.assertRaises(ValueError, self.run_case)

    def test_mispaired_lots(self):
        self.series()
        self.c["issue"] = "In the January 3 Offering, the Company issued 100 units."
        self.assertRaises(ValueError, self.run_case)

    def test_mispaired_net(self):
        self.series()
        self.c["net"] = "The gross proceeds from the January 3 Offering were $8, net proceeds were approximately $7."
        self.assertRaises(ValueError, self.run_case)

    def test_no_gross_as_net(self):
        self.series()
        self.c["net"] = "The gross proceeds from the January 1 Offering were $8, net proceeds were approximately $7."
        self.n["net_usd"] = ["net", "8", 1]
        self.assertRaises(ValueError, self.run_case)

    def test_gross_not_receipt(self):
        self.c["gross"] = "gross proceeds of $2 million"
        self.n["received_usd"] = ["gross", "2", 1000000]
        self.assertRaises(ValueError, self.run_case)

    def test_conditional(self):
        self.c["receipt"] = "The Company expects to receive net proceeds of $2 million"
        self.n["received_usd"] = ["receipt", "2", 1000000]
        self.assertRaises(ValueError, self.run_case)

    def test_scale(self):
        self.c["receipt"] = "The Company received net proceeds of $2 million"
        self.n["received_usd"] = ["receipt", "2", 1]
        self.assertRaises(ValueError, self.run_case)

    def test_receipt(self):
        self.c["receipt"] = "The Company received net proceeds of $1.52 million"
        self.n["received_usd"] = ["receipt", "1.52", 1000000]
        r = self.run_case()
        self.assertEqual(r["amounts"]["received_usd"], 1520000)
        self.assertIsNone(r["current_cash"])

    def test_unregistered(self):
        self.c["unregistered"] = "These securities have not been registered under the Act."
        r = self.run_case()
        self.assertEqual(r["registered_route_at_filing"], "blocked_on_reviewed_route")
        self.assertIsNone(r["current_resale"])

    def test_future(self):
        self.days["agreement"] = "2027-01-01"
        self.c["agreement"] = self.c["agreement"].replace("2026", "2027")
        self.assertRaises(ValueError, self.run_case)

    def test_duplicate_quote(self):
        self.assertRaises(ValueError, unique, "x x", "x")

    def test_fractional(self):
        self.assertIn("fractional", cues("net proceeds from fractional entitlements"))

    def test_bad_grouping(self):
        self.assertRaises(ValueError, amount, "1,23", 1)

    def test_announced(self):
        self.c["close"] = "The offering is expected to close on January 4."
        self.assertRaises(ValueError, self.run_case)
