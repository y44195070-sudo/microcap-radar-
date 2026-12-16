import unittest
from supply_bridge import reconcile, scenario, crosscheck, extract, note_terms


class SupplyTests(unittest.TestCase):
    args = (100, 20, 80, 30, 10, 70, 100, 200)

    def test_exercise_included(self):
        self.assertEqual(reconcile(*self.args)["modeled_close"], 130)

    def test_duplicate(self):
        with self.assertRaises(ValueError):
            reconcile(100, 20, 80, 40, 10, 70, 100, 200)

    def test_invalid_counts(self):
        for i in range(8):
            args = list(self.args)
            args[i] += 1
            with self.assertRaises(ValueError):
                reconcile(*args)

    def test_negative(self):
        with self.assertRaises(ValueError):
            reconcile(100, 20, 80, 10, -10, 90, 100, 200)

    def test_no_attribution(self):
        r = scenario(reconcile(*self.args), 150, 15, 24, 10)
        self.assertEqual(r["if_only_pfw_remaining_pre"], 50)
        self.assertEqual(r["gap"], 9)
        self.assertIsNone(r["verified_gap_attribution"])
        self.assertIsNone(r["current_float"])

    def test_over_capacity(self):
        for pre in (120, 210):
            r = scenario(reconcile(*self.args), pre, pre//10, 24, 10)
            self.assertIsNone(r["if_only_pfw_remaining_pre"])

    def test_bad_ratio(self):
        with self.assertRaises(ValueError):
            scenario(reconcile(*self.args), 150, 15, 24, 100)

    def test_conflict(self):
        with self.assertRaises(ValueError):
            extract(r"shares (\d+)", "shares 3 shares 4")

    def test_missing_note(self):
        with self.assertRaises(ValueError):
            note_terms("76% of VWAP")

    def test_alert(self):
        e = dict(symbol="X", day="2026-10-20", ratio=5, disclosure=None)
        a = dict(e, posted="2026-10-19", cik="1",
                 url="https://www.nasdaqtrader.com/TraderNews.aspx?id=ECA2026-1")
        market = {"X": {"cik":"1"}}
        self.assertEqual(crosscheck([e], market, [a]), [])
        self.assertTrue(crosscheck([e], market, []))
        for bad in [dict(a, ratio=6), dict(a, cik="2"), dict(a, posted="2026-10-21")]:
            with self.assertRaises(ValueError):
                crosscheck([e], market, [bad])
        with self.assertRaises(ValueError):
            crosscheck([e], market, [a, a])
