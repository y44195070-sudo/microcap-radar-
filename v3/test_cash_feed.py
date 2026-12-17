import unittest
from cash_feed import amount,estimate,evidence,verify_table,Decimal


class CashFeedTests(unittest.TestCase):
    def setUp(self):
        self.text=("U.S. dollars in thousands Assets Current assets Cash and cash equivalents $ 1,342 "
                   "Restricted cash 23 Net cash used in operating activities (9,567 ) "
                   "Purchase of property and equipment (42 )")
        self.period=("2026-01-01","2026-09-30","2026-12-15")

    def test_units(self):
        t=verify_table(self.text,1342000,-9567000)
        self.assertEqual(t["equipment"],42000)
        self.assertFalse(t["doubt"])

    def test_exclude_restricted(self):
        for c in [1365000,1342]:
            with self.assertRaises(ValueError):
                verify_table(self.text,c,-9567000)

    def test_mixed(self):
        with self.assertRaises(ValueError):
            verify_table(self.text+" Current assets Cash and cash equivalents $ 100",1342000,-9567000)

    def test_past_is_not_current(self):
        r=estimate(1342000,-9567000,*self.period)
        self.assertTrue(r["past"])
        self.assertIsNone(r["current_cash"])
        self.assertEqual(r["booked_funding"],0)
        self.assertEqual(r["base"]["zero_cash_day"],"2026-11-07")
        self.assertGreater(Decimal(r["six_month_operating_gap"]),5000000)

    def test_capex(self):
        r=estimate(17295000,-8356000,*self.period,61559000)
        self.assertEqual(round(float(r["stress"]["months"]),2),2.22)
        self.assertEqual(round(float(r["base"]["months"]),2),18.56)
        self.assertEqual(Decimal(r["six_month_operating_gap"]),0)

    def test_positive(self):
        r=estimate(500,10,*self.period)
        self.assertIsNone(r["base"]["months"])
        self.assertIsNone(r["base"]["zero_cash_day"])

    def test_stale(self):
        with self.assertRaises(ValueError):
            estimate(500,-10,"2025-01-01","2025-12-31","2026-12-15")

    def test_event_deduplication(self):
        doc=("Committed Equity Facility of up to $50 million",{"source":"a"})
        refs=evidence([doc,doc])
        self.assertEqual(len(refs),1)
        self.assertEqual(refs[0]["key"],"equity")
        self.assertNotIn("cash",refs[0])
