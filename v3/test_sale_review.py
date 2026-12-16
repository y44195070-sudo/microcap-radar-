from unittest import TestCase
from sale_review import checkpoint, components, cover, linked, reviewed_sale

CUT = "2026-12-14T22:00:00Z"
DOC = dict(cik="0000000001",symbol="XYZ",accepted=CUT,number="333-100")
NOTICE = dict(effective_date="2026-12-10",form="F-3")
EFFECT = dict(DOC,form="EFFECT",filed="2026-12-10")
GATES = dict(registered=True,effective=True,transferable=True,
             unrestricted=True,prospectus_usable=True)


def sale(n=100,gates=GATES,doc=DOC):
    return reviewed_sale(CUT,"XYZ","lot","holder",["a"],{"a":doc},100,n,gates)


class SaleTests(TestCase):
    def test_missing_effect(self):
        self.assertIsNone(checkpoint(None,60))

    def test_calendar_not_release(self):
        self.assertEqual(checkpoint("2026-12-03",60),"2027-02-01")
        self.assertIsNone(sale(gates=dict(GATES,unrestricted=None))["reviewed_sale_quantity"])

    def test_bad_duration(self):
        with self.assertRaises(ValueError):
            checkpoint(None,-1)

    def test_sale(self):
        self.assertEqual(sale(20)["reviewed_sale_quantity"],20)

    def test_zero(self):
        self.assertEqual(sale(0)["reviewed_sale_quantity"],0)

    def test_not_known(self):
        self.assertIsNone(sale(None)["reviewed_sale_quantity"])

    def test_gate(self):
        for k in GATES:
            for value in [None,False]:
                self.assertIsNone(sale(gates=dict(GATES,**{k:value}))["reviewed_sale_quantity"])

    def test_bypass(self):
        with self.assertRaises(ValueError):
            sale(gates=dict(GATES,issued=True))

    def test_excess(self):
        with self.assertRaises(ValueError):
            sale(101)

    def test_future(self):
        with self.assertRaises(ValueError):
            sale(doc=dict(DOC,accepted="2026-12-15T00:00:00Z"))

    def test_company(self):
        with self.assertRaises(ValueError):
            sale(doc=dict(DOC,symbol="ABC"))

    def test_effect_identity(self):
        self.assertEqual(linked(DOC,EFFECT,NOTICE,"F-3")["number"],"333-100")
        for k in ["cik","form","number","filed"]:
            with self.assertRaises(ValueError):
                linked(DOC,dict(EFFECT,**{k:"other"}),NOTICE,"F-3")

    def test_other_form(self):
        with self.assertRaises(ValueError):
            linked(DOC,EFFECT,NOTICE,"F-1")

    def test_duplicate(self):
        with self.assertRaises(ValueError):
            components(20,[("one",10),("one",10)])

    def test_total(self):
        with self.assertRaises(ValueError):
            components(21,[("one",10),("two",10)])

    def test_cover_missing(self):
        with self.assertRaises(ValueError):
            cover("test",["a"],"begin","end")
