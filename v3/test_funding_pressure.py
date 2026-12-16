from unittest import TestCase
from funding_pressure import schedule, stress, exercise, threshold, run


class FundingPressure(TestCase):
    def test_calendar(self):
        row=schedule("2026-12-09","2027-03-24",16,101250,1620000,"2026-12-14")
        self.assertEqual((row["elapsed"],row["next_after_cutoff"]),(1,"2026-12-16"))
        self.assertIsNone(row["paid"])

    def test_last(self):
        self.assertIsNone(schedule("2026-10-01","2026-10-01",1,5,5,"2026-10-01")["next_after_cutoff"])

    def test_face(self):
        with self.assertRaises(ValueError):
            schedule("2026-10-01","2026-10-01",1,5,6,"2026-10-01")

    def test_end(self):
        with self.assertRaises(ValueError):
            schedule("2026-10-01","2026-10-02",1,5,5,"2026-10-01")

    def test_no_double_count(self):
        d=stress(0,100,10,100,0,0,100,10,1)
        self.assertEqual((d["gap"],d["modeled_sweep"],d["gap_after_hypothetical"]),("200","20","100"))

    def test_sweep_cap(self):
        self.assertEqual(stress(1,100,10,100,0,0,5,10,1)["modeled_sweep"],"5")

    def test_historical_retained(self):
        d=stress(100,100,10,0,110,10,10,10,1)
        self.assertEqual((d["resources_before_burn"],d["gap"]),("200","0"))

    def test_bad_net(self):
        with self.assertRaises(ValueError):
            stress(0,100,10,0,10,20,5,10,1)

    def test_basis(self):
        with self.assertRaises(ValueError):
            exercise(100,2,10,"post","pre")

    def test_not_booked(self):
        self.assertEqual(exercise(100,2,10,"post","post")["booked"],0)

    def test_near_strike(self):
        self.assertFalse(exercise(10,2,2,"a","a")["positive_intrinsic"])

    def test_no_price_target(self):
        self.assertIsNone(exercise(1,10,1,"a","a")["target"])

    def test_no_low(self):
        self.assertIsNone(threshold(1,0,None,[1,1,1]))

    def test_threshold_hit(self):
        self.assertIsNone(threshold(1,0,"0.89",[1,1,1]))

    def test_higher_notice(self):
        self.assertIsNone(threshold(1,2,1,[1,1,1]))

    def test_date_included(self):
        self.assertEqual(threshold(1,0,"0.9",[1,1,"0.95"]),"0.855")

    def test_bad_window(self):
        with self.assertRaises(ValueError):
            threshold(1,0,1,[1,2,1])

    def test_no_backdating(self):
        with self.assertRaises(ValueError):
            run({"asof":"2026-11-01"})
