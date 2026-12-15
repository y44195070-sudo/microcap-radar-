import unittest
from issuer_audit import seed, record, financial, merge_statement, join_exercise
from sources import document

C = "0000000001"
A = "0000000001-26-000001"
DAY = "2026-12-14"
CUT = DAY+"T16:00:00Z"


class Integration(unittest.TestCase):
    def setUp(self):
        self.b = {}
        self.d = dict(filed=DAY, accepted=CUT, source=dict(
            received=CUT, url=document(C,A)[1], sha256="a"*64))
        self.f = dict(acc=A, filed=DAY, end=DAY, unit="USD", value=5)
        self.x = dict(cik=C, current_cash=None, cash=self.f, source=self.d["source"],
                      operating=dict(self.f,start="2026-01-01"), history={"months":4})
        self.deal = dict(dates={"agreement":DAY,"close":DAY}, amounts={"units":10})
        self.obs = dict(agreement=DAY, closed=DAY, common_original=10, exercised_to_date=2,
                        original_less_exercises=8, asof=DAY, filed=DAY, current_rights=None)

    def add(self):
        return record(self.b,C,A,self.d,"sample",DAY,CUT)

    def test_alias(self):
        self.assertEqual(seed([dict(cik=C,symbol="A",legacy="B")])[1]["B"],C)

    def test_ambiguous(self):
        self.assertRaises(ValueError,seed,[dict(cik=C,symbol="A",legacy="B"),
                          dict(cik="0000000002",symbol="B",legacy="B")])

    def test_dedupe(self):
        self.add()
        self.add()
        self.assertEqual(len(self.b),1)
        self.assertEqual(self.b[A]["layers"],["sample"])

    def test_mixed_hash(self):
        self.add()
        self.d["source"]["sha256"]="b"*64
        self.assertRaises(ValueError,self.add)

    def test_company(self):
        self.d["source"]["url"]=document("0000000002",A)[1]
        self.assertRaises(ValueError,self.add)

    def test_time(self):
        self.d["accepted"]="2026-12-14T16:00:01Z"
        self.assertRaises(ValueError,self.add)

    def test_quarantine(self):
        self.add()
        self.d["quarantine"]="issuer mismatch"
        self.assertTrue(self.add()["quarantine"])

    def test_mixed_currency(self):
        self.x["operating"]["unit"]="HKD"
        self.assertRaises(ValueError,financial,self.x,C,DAY)

    def test_mixed_period(self):
        self.x["operating"]["end"]="2026-11-30"
        self.assertRaises(ValueError,financial,self.x,C,DAY)

    def test_conflict(self):
        self.x["reconciliation"]="conflict"
        self.assertIsNone(financial(self.x,C,DAY))

    def test_no_old_overlay(self):
        self.assertEqual(merge_statement(self.f,dict(end="2025-01-01")),self.f)

    def test_equal_period_conflict(self):
        f=financial(self.x,C,DAY)
        self.assertRaises(ValueError,merge_statement,f,dict(f,cash=50))

    def test_exercise(self):
        join_exercise({"a":self.deal},self.obs)
        self.assertEqual(self.deal["exercise"]["original_less_exercises"],8)
        self.assertRaises(ValueError,join_exercise,{"a":self.deal},self.obs)

    def test_overdraw(self):
        self.obs.update(exercised_to_date=11,original_less_exercises=-1)
        self.assertRaises(ValueError,join_exercise,{"a":self.deal},self.obs)

    def test_ambiguous_lot(self):
        self.assertRaises(ValueError,join_exercise,{"a":self.deal,"b":self.deal},self.obs)
