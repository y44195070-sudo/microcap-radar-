from unittest import TestCase
from trigger_lab import classify, event_reset, zero_option, scope, stress


class TriggerLab(TestCase):
    def test_no_trigger(self):
        for k in ("split","issue"):
            self.assertEqual(event_reset(2,"0.1",kind=k,eligible=False),
                             dict(price="2",factor="1"))

    def test_no_increase(self):
        self.assertEqual(event_reset(2,3,kind="split",eligible=True)["factor"],"1")

    def test_preserve(self):
        for i in range(1,101):
            r = event_reset(100,i,kind="split",eligible=True)
            self.assertAlmostEqual(float(r["price"])*float(r["factor"]),100)

    def test_par(self):
        r = event_reset(10,1,kind="split",eligible=True,par=2)
        self.assertEqual(r,dict(price="2",factor="5"))

    def test_issue_not_split(self):
        for low,offer in [(3,2),(2,3)]:
            r = event_reset(5,low,kind="issue",eligible=True,issue=offer)
            self.assertEqual(r,dict(price="2",factor=None))

    def test_ineligible_issue(self):
        for x in (None,2,3):
            with self.assertRaises(ValueError):
                event_reset(2,1,kind="issue",eligible=True,issue=x)

    def test_mixed_trigger(self):
        with self.assertRaises(ValueError):
            event_reset(2,1,kind="split",eligible=True,issue=1)

    def test_unknown_status(self):
        with self.assertRaises(ValueError):
            event_reset(2,1,kind="split",eligible=None)

    def test_unavailable(self):
        for v in (2,3):
            self.assertFalse(zero_option(2,1,v,10)["available"])

    def test_cap(self):
        for cap in (0,50,100,200):
            self.assertEqual(zero_option(2,1,1,50,cap)["capped"],str(min(100,cap)))

    def test_unknown_cap(self):
        self.assertIsNone(zero_option(2,1,1,50)["capped"])

    def test_floor(self):
        self.assertEqual(zero_option(2,1,"0.25",50)["raw"],"100")

    def test_units(self):
        self.assertEqual(zero_option(2,1,1,100)["raw"],zero_option(100,50,50,100)["raw"])

    def test_bad_price(self):
        for v in (0,-1,"NaN"):
            with self.assertRaises(ValueError):
                zero_option(2,1,v,100)

    def test_scope(self):
        for t in ("missing", "start abc", "start start end"):
            with self.assertRaises(ValueError):
                scope(t,"start","end")

    def test_ambiguous(self):
        with self.assertRaises(ValueError):
            classify("Exhibit A Form of Common Warrant July 2026 Preferred Shares")

    def test_no_keyword_guess(self):
        self.assertEqual(classify("reverse split floor price may be adjusted"),[])

    def test_stress(self):
        rows = stress(76,92,dict(strike="2.04",floor="0.28"))
        self.assertEqual([r["drop_pct"] for r in rows],[0,30,50,70,90])
        self.assertEqual(rows[2]["zero_per_100"]["raw"],"200")
        self.assertTrue(all(r["no_event_factor"]=="1" for r in rows))
