import unittest
from float_snapshot import comparison, span, percent, group, resale


class FloatTests(unittest.TestCase):
    def setUp(self):
        self.lot=dict(basis="issuer/A",asof="2026-12-11",source="x",shares=20,
                      state="restricted",disjoint=True,lot="same")
        self.row=dict(symbol="T",source="a",url="source",filed="2026-12-12",cik="0000000001",
                      known="2026-12-12T16:00:00Z",values={"shares":"30"})

    def bounds(self,*lots):
        return span(100,"issuer/A","2026-12-11",lots)

    def test_same_lot(self):
        v=self.bounds(self.lot,dict(self.lot,source="other"))
        self.assertEqual(v["upper"],80)
        self.assertIsNone(v["point"])
        self.assertIsNone(comparison(10,v)["exact"])

    def test_invalid(self):
        for change in [dict(asof="2026-12-10"),dict(basis="issuer/B"),dict(shares=21),
                       dict(disjoint=False),dict(lot="new",shares=81),dict(state="tradable")]:
            with self.subTest(change=change),self.assertRaises(ValueError):
                self.bounds(self.lot,dict(self.lot,**change))

    def test_unknown(self):
        v=self.bounds(dict(self.lot,state="unknown"))
        self.assertEqual((v["lower"],v["upper"]),(0,100))
        self.assertIsNone(comparison(45,v)["over_lower"])

    def test_threshold(self):
        for n,model,status in [(10000000,False,"within"),(10000001,False,"unknown"),(10,True,"conditional")]:
            self.assertEqual(span(n,"a","2026-12-11",[],model=model)["screen"],status)

    def test_verified_above(self):
        v=span(20000000,"issuer/A","2026-12-11",
               [dict(self.lot,state="tradable",shares=12000000)])
        self.assertEqual(v["screen"],"above")

    def test_zero_and_rounding(self):
        self.assertIsNone(comparison(1,self.bounds(dict(self.lot,shares=100)))["over_upper"])
        self.assertEqual(percent([2,3]),"66.6%")

    def test_resale(self):
        text=("based on 100 shares of common stock outstanding as of December 9, 2026 "
              "Shares of Common Stock outstanding after completion of this offering 130 Shares, "
              "assuming the conversion of all Series D Preferred Stock at the Floor Price "
              "Common Stock Offered by Selling Stockholders 30 Shares")
        self.assertEqual(resale(self.row,text)["outstanding"],100)
        for bad in [text.replace("130","160"),text+" based on 110 shares of common stock outstanding as of December 9, 2026"]:
            with self.assertRaises(ValueError):
                resale(self.row,bad)

    def test_group(self):
        t=("<issuerCIK>0000000001</issuerCIK> <dateOfEvent>12/11/2026</dateOfEvent> "
           "Based on 150 WISeSat Ordinary Shares outstanding (consisting of 100 WISeSat Ordinary Shares "
           "outstanding as of the Closing plus the 50 Additional Shares) On December 11, 2026, the Issuer "
           "issued 50 Additional Shares to SEALSQ. The Additional Shares are subject to the lock-up described under")
        self.assertEqual(group(self.row,t)["envelope"]["upper"],100)
        for bad in [t.replace("150","200"),t.replace("are subject","were subject"),t.replace("12/11","12/10")]:
            with self.assertRaises(ValueError):
                group(self.row,bad)
