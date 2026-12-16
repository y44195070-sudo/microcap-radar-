import unittest
from share_scenarios import offering, ledger, conversion_example, panel


class ShareScenarios(unittest.TestCase):
    def setUp(self):
        self.row = dict(symbol="EX",source="b",known="2026-12-11T11:01:00Z",filed="2026-12-11",
                        values=dict(strike="0.72",floor="0.06",factor="1.5",issued="35",shares="100"))
        self.item = dict(symbol="EX",known=self.row["known"],type="offering",sources=["a","b"],
                         units=100,issued=35,included=25,remaining=65,floor="0.06",
                         scenarios=dict(cash=1200,alternative=1800))
        self.rows = [dict(source="a"),self.row,dict(source="c")]
        self.history = dict(linked=[],pending=[])

    def result(self,items):
        return ledger(dict(linked=items,pending={}),self.history,self.rows,None)

    def test_independent_paths(self):
        r = offering(self.item,self.row)
        self.assertEqual((r["direct"],r["early"],r["issued"]),(10,25,35))
        self.assertEqual([v["additional_with_pre"] for v in r["cases"]],[165,215,1265,1865])
        self.assertEqual([v["additional_without_pre"] for v in r["cases"]],[100,150,1200,1800])

    def test_no_extra_supply(self):
        item = dict(self.item,remaining=0,issued=100,included=90)
        row = dict(self.row,values=dict(self.row["values"],issued="100"))
        for v in offering(item,row)["cases"]:
            self.assertEqual(v["additional_with_pre"],v["common"])

    def test_invalid(self):
        for key,x in [("issued",60),("included",36),("remaining",-1),("units",True),
                      ("floor","0.05"),("scenarios",dict(cash=1200,alternative=3000))]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                offering(dict(self.item,**{key:x}),self.row)

    def test_pending(self):
        result = self.result([dict(self.item,included=50)])
        self.assertEqual(set(result["pending"]),{"a","b"})
        self.assertEqual(result["outside_scope"],["c"])
        self.assertFalse(result["transactions"])

    def test_duplicate(self):
        with self.assertRaises(ValueError):
            self.result([self.item,self.item])

    def test_coverage(self):
        book = self.result([self.item])
        self.assertEqual(book["covered_filings"],2)
        html,css = panel(book)
        self.assertEqual(html.count('class="estimate '),8)
        self.assertEqual(css.count('.scenario:has('),8)

    def test_single_conversion(self):
        self.assertEqual(conversion_example(100000,"0.87"),114943)
        self.assertEqual(conversion_example(100000,"0.10"),1000000)
        for bad in [0,-1,False,None]:
            with self.assertRaises(ValueError):
                conversion_example(bad,"0.10")
