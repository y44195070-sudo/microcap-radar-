from unittest import TestCase
from facility_review import availability, cooldown, put_model, room, shelf, timing

G = dict.fromkeys(("registration","prospectus","contract","covenants","notice","other"),True)


def example(**kwargs):
    args = dict(prior=[1]*5,volumes=[100000]*3,closes=[1]*3,valuation=["0.4","0.6","0.8"],
                complete=True,ownership=(1000000,0),registered_left=100000,usd_left=125000000)
    return put_model(**dict(args,**kwargs))


class FacilityTests(TestCase):
    def test_net_not_gross(self):
        self.assertIsNone(room(4000000,None))

    def test_gross(self):
        self.assertEqual(room(4273000,3534000),"739000")

    def test_excess(self):
        with self.assertRaises(ValueError):
            room(5,6)

    def test_one_third(self):
        self.assertEqual(shelf(10000000,1000000,True),"2333333.33")
        self.assertEqual(shelf(10000000,4000000,True),"0")

    def test_unknown_rule(self):
        self.assertIsNone(shelf(20000000,0,None))
        self.assertIsNone(shelf(20000000,None,True))

    def test_threshold(self):
        with self.assertRaises(ValueError):
            shelf(75000000,0,True)

    def test_no_completion(self):
        self.assertIsNone(timing(None)["agent_exception"])

    def test_checkpoint(self):
        self.assertEqual(timing("2026-12-01")["agent_exception"],"2027-01-01")

    def test_historical_blocks(self):
        for status in ["terminated","suspended","restricted","exhausted"]:
            self.assertEqual(availability(status,G,[739000])[1],"0")

    def test_active_needs_conditions(self):
        for k in G:
            self.assertIsNone(availability("active",dict(G,**{k:None}),[20])[1])
            self.assertEqual(availability("active",dict(G,**{k:False}),[20])[1],"0")

    def test_missing_gate(self):
        with self.assertRaises(ValueError):
            availability("active",{},[10])

    def test_minimum(self):
        self.assertEqual(availability("active",G,[50,40,20])[1],"20")
        self.assertIsNone(availability("active",G,[50,None])[1])

    def test_price_conflict(self):
        m=example()
        self.assertEqual((m["contract_price"],m["summary_price"]),("0.57","0.38"))
        self.assertIsNone(m["actual_draw"])

    def test_price_not_final(self):
        self.assertIsNone(example(complete=False)["contract_price"])

    def test_valuation_short(self):
        with self.assertRaises(ValueError):
            example(valuation=[1,2])

    def test_low_three(self):
        self.assertEqual(example(prior=[1,10,3,4,2])["initial"],"1.9")

    def test_caps(self):
        self.assertEqual(example()["modeled_after_caps"],52520)
        self.assertEqual(example(registered_left=30000)["modeled_after_caps"],30000)
        self.assertEqual(example(usd_left=20000)["modeled_after_caps"],0)
        self.assertIsNone(example(ownership=None)["modeled_after_caps"])

    def test_thin_volume(self):
        self.assertEqual(example(volumes=[1000]*3)["modeled_after_caps"],0)

    def test_volume_ceiling(self):
        self.assertEqual(example(closes=["0.5",1,2])["volume_ceiling_usd"],"100000")
        self.assertEqual(example(volumes=[5000000]*3)["volume_ceiling_usd"],"2500000")

    def test_waiver(self):
        self.assertFalse(cooldown(True,100,300))
        self.assertFalse(cooldown(False,100,301))
        self.assertTrue(cooldown(True,100,301))

    def test_invalid_volume(self):
        with self.assertRaises(ValueError):
            example(volumes=[100,200,-1])
