import unittest
from datetime import datetime, time, timedelta

from event_windows import NY, align, good, intraday, measure, phase, sensitivity


class Windows(unittest.TestCase):
    def setUp(self):
        self.days = [f"2026-10-{i:02}" for i in range(1,27)]
        self.b = {d: [10, 11, 9, 10, 100] for d in self.days}
        self.b[self.days[20]] = [12, 15, 10, 13, 500]
        self.start = datetime(2026, 10, 1, 9, 30, tzinfo=NY)
        self.cal = {self.days[0]: time(13)}

    def calc(self, splits=()):
        return measure(self.days, 20, self.b, set(splits))

    def test_boundary(self):
        v = self.calc()
        self.assertTrue(v["spike"])
        self.assertEqual(v["volume_multiple"], 5)
        self.assertEqual(v["close_change"], 30)

    def test_volume_alone(self):
        self.b[self.days[20]][1] = 14.9
        self.assertFalse(self.calc()["spike"])

    def test_price_alone(self):
        self.b[self.days[20]][4] = 499
        self.assertFalse(self.calc()["spike"])

    def test_reverse_split(self):
        self.assertEqual(self.calc(self.days[:1])["reason"], "split")

    def test_future_split(self):
        v = self.calc(self.days[-1:])
        self.assertIsNone(v["next_five_close"])
        self.assertTrue(v["spike"])

    def test_no_forward_leak(self):
        a = self.calc()
        self.b[self.days[-1]] = [40, 40, 40, 40, 1000]
        b = self.calc()
        self.assertNotEqual(a.pop("next_five_close"), b.pop("next_five_close"))
        self.assertEqual(a, b)

    def test_short(self):
        self.assertEqual(measure(self.days, 19, self.b, set())["reason"], "window")

    def test_missing(self):
        del self.b[self.days[2]]
        self.assertEqual(self.calc()["reason"], "missing_or_disagree")

    def test_crossfeed(self):
        day = self.days[0]
        r = dict(t=day,o=10,h=11,l=9,c=10,v=140)
        self.assertIsNone(align(self.b,[r])[day])
        self.assertRaises(ValueError, align, self.b, [r,r])

    def test_bad_candle(self):
        self.assertFalse(good([10,10,9,12,100]))
        self.assertFalse(good([10,11,9,10,0]))

    def test_early_close(self):
        self.assertEqual(phase(self.start.replace(hour=13),self.cal), "after")

    def test_at_open(self):
        self.assertEqual(phase(self.start,self.cal), "during")
        self.assertEqual(phase(self.start-timedelta(seconds=1),self.cal), "before")

    def test_non_session(self):
        self.assertEqual(phase(self.start,{}), "non_session")

    def test_partial_bar(self):
        later = self.start + timedelta(minutes=5)
        bars = {self.start: [10,11,9,10,100], later:[10,20,9,19,100]}
        v = intraday(bars, later + timedelta(seconds=1), [10,20,9,19,200])
        self.assertEqual(v["pre_high"],11)
        self.assertEqual(v["count"],1)

    def test_missing_bar(self):
        self.assertIsNone(intraday({},self.start+timedelta(minutes=10),[1,1,1,1,100]))

    def test_sensitivity(self):
        right = dict(self.b)
        right[self.days[20]] = [12, 14.99, 10, 13, 500]
        self.assertIsNone(sensitivity(self.days,20,self.b,right,self.b,set()))
