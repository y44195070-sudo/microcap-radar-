import unittest
from float_audit import direct, envelope, estimates, factor, joint


class FloatAudit(unittest.TestCase):
    day = "2026-10-01"
    lot = ("lot", 20, "source", "ordinary", day)

    def test_duplicate_lot(self):
        self.assertEqual(envelope(100, "ordinary", self.day, [self.lot]*2),
                         dict(lower=0, upper=80, point=None))

    def test_other_class(self):
        with self.assertRaises(ValueError):
            envelope(100, "class F", self.day, [self.lot])

    def test_date_change(self):
        with self.assertRaises(ValueError):
            envelope(100, "ordinary", "2026-10-02", [self.lot])

    def test_overcount(self):
        with self.assertRaises(ValueError):
            envelope(10, "ordinary", self.day, [self.lot])

    def test_equal_distinct(self):
        self.assertEqual(direct([("A", 8), ("B", 8), (" a ", 8)], 16), [8,8])

    def test_conflict(self):
        with self.assertRaises(ValueError):
            direct([("A", 1), ("A", 2)], 2)

    def test_partial(self):
        with self.assertRaises(ValueError):
            direct([("A", 1)], 2)

    def test_no_inferred_holders(self):
        with self.assertRaises(ValueError):
            joint("146684.00 146684.00")

    def test_authorized(self):
        self.assertIsNone(estimates("authorized from 100 to approximately 20", 5))

    def test_rounding(self):
        self.assertTrue(estimates("outstanding from 101 to approximately 21", 5)["within_one_share"])

    def test_gap(self):
        self.assertFalse(estimates("outstanding from 101 to approximately 29", 5)["within_one_share"])

    def test_reviewed_reverse(self):
        self.assertEqual(factor("1-for-20"), factor("20-for-1"))

    def test_other_ratio(self):
        with self.assertRaises(ValueError):
            factor("3-for-2")
