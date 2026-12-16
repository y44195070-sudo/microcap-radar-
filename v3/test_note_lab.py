from unittest import TestCase
from note_lab import quote, capacity, anniversary, modes, reset, field


class NoteLab(TestCase):
    def q(self, v, price="1", floor="0.1", method="low", **kw):
        return quote(10000, price, floor, v, rate=76, method=method, length=7, **kw)

    def test_one_last_drop(self):
        v = ["1"]*6+["0.5"]
        self.assertEqual(self.q(v)["gross"], 26316)
        self.assertLess(self.q(v, method="mean")["gross"], 26316)

    def test_floor(self):
        self.assertEqual(self.q(["0.05"]*7)["gross"], self.q(["0.1"]*7)["gross"])

    def test_floor_cash(self):
        r = self.q(["0.05"]*7, floor="0.19", prior_high="0.09")
        self.assertTrue(r["strict_floor"])
        self.assertEqual(r["conditional_cash_before_deferral"], "39999.92")

    def test_missing_high(self):
        self.assertIsNone(self.q(["0.05"]*7)["conditional_cash_before_deferral"])

    def test_strike_below_floor(self):
        r = self.q(["0.01"]*7, price="0.05")
        self.assertFalse(r["strict_floor"])
        self.assertEqual(r["price"], "0.05")

    def test_tie(self):
        self.assertTrue(self.q(["1"]*7, floor="0.76")["boundary_review"])

    def test_notice_window(self):
        for k in [9,71]:
            self.assertEqual(modes(k, True), ["base"])
        for k in [10,70]:
            self.assertEqual(modes(k, None), ["base","waiver"])
            self.assertEqual(modes(k, False), ["base"])
            self.assertEqual(modes(k, True), ["waiver"])

    def test_bad_status(self):
        with self.assertRaises(ValueError):
            modes(10,"no")

    def test_incomplete(self):
        for v in [[1]*6, [1]*8, [1]*6+[0], [1]*6+["NaN"]]:
            with self.assertRaises(ValueError):
                self.q(v)

    def test_six_month(self):
        self.assertEqual(anniversary("1",[2,2,2,2,1]), "0.2")
        self.assertEqual(anniversary("1",[1,1,1,1,2]), "0.24")
        self.assertEqual(anniversary("1",[10]*5), "1")

    def test_split_reset(self):
        self.assertEqual(reset("10", [9]*10+[3,4,5,6,7], length=15, lowest=5, session=16), "5")
        self.assertEqual(reset("2", [5]*15, length=15, lowest=5, session=16), "2")

    def test_too_early(self):
        with self.assertRaises(ValueError):
            reset("10", [1]*15, length=15, lowest=5, session=15)

    def test_blocker(self):
        self.assertEqual(capacity(9001,0,"9.99"),999)
        self.assertEqual(capacity(10000,999,"9.99"),0)
        self.assertEqual(capacity(10000,1200,"9.99"),0)

    def test_bad_holdings(self):
        with self.assertRaises(ValueError):
            capacity(12,13,"9.99")

    def test_conflicting_fields(self):
        with self.assertRaises(ValueError):
            field(r"rate (\d+)", "rate 76 rate 90")

    def test_monotonic(self):
        shares = [self.q([str(i/100)]*7)["gross"] for i in range(1,301)]
        self.assertEqual(shares, sorted(shares,reverse=True))

    def test_asof(self):
        from note_lab import prior_vwaps
        dates = [f"2026-12-0{i}T21:00:00Z" for i in (1,2,3)]
        rows = [dict(source="test", close=d, known=d, kind="daily_vwap",
                     basis="post", value=str(i+1)) for i,d in enumerate(dates)]
        args = (dates, dates[-1], "post", 2)
        self.assertEqual(prior_vwaps(rows, *args), ["1","2"])
        for change in [dict(kind="close"),dict(basis="pre"),
                       dict(known="2026-12-04T00:00:00Z"),dict(source="")]:
            with self.assertRaises(ValueError):
                prior_vwaps([rows[0],dict(rows[1],**change)], *args)
