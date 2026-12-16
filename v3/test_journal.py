import sqlite3
from unittest import TestCase
from journal import SCHEMA, RULES, money, pair, publish

A=dict(form="6-K",acc="0001493152-26-046619",filed="2026-10-09",accepted="2026-10-09T01:02:03Z",
       cik="1",symbol="TEST",meta={"url":"https://www.sec.gov/a"},part="form.htm")
B=dict(A,form="6-K/A",acc="0001493152-26-049880",accepted="2026-11-04T01:02:03Z")
T="Form 6-K filed on October 9, 2026 (the original), which incorrectly stated net proceeds of $4.59 million instead of approximately $5.58 million. All other information in the Original 6-K remains unchanged."
def changes(b=B,t=T):
    return list(pair(A,"received net proceeds of $4.59 million, net",b,t,RULES[0]))


class Corrections(TestCase):
    def test_scaled(self):
        self.assertEqual(changes()[1]["values"],dict(usd=5580000,approximate=True))
        self.assertEqual(changes()[0]["values"]["usd"],4590000)

    def test_whole(self):
        self.assertEqual(money("$30,000,000")["usd"],30000000)

    def test_unknown_unit(self):
        with self.assertRaises(ValueError):
            money("$4.59 billion")

    def test_old_mismatch(self):
        with self.assertRaises(ValueError):
            changes(t=T.replace("4.59","4.55"))

    def test_wrong_company(self):
        with self.assertRaises(ValueError):
            changes(dict(B,cik="2"))

    def test_wrong_form(self):
        with self.assertRaises(ValueError):
            changes(dict(B,form="6-K"))

    def test_wrong_date(self):
        with self.assertRaises(ValueError):
            changes(t=T.replace("October 9","October 7"))

    def test_wrong_order(self):
        with self.assertRaises(ValueError):
            changes(dict(B,accepted=A["accepted"]))

    def test_broader_amendment(self):
        with self.assertRaises(ValueError):
            changes(t=T.split("All other")[0])

    def test_original_only(self):
        self.assertEqual(len(changes(None)),1)


class Durable(TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.executescript(SCHEMA)
        self.row=dict(id="a",cik="1",topic="split",source="orig",values={"ratio":20},prior=None,before=None)
        self.cancel=dict(self.row,id="b",source="later",prior="orig",before={"ratio":20},values={},state="cancelled")

    def test_tombstone(self):
        r=publish(self.db,[self.row,self.cancel])
        self.assertEqual(r["current"],[self.cancel])
        self.assertEqual(r["candidates"],[self.cancel])
        self.assertEqual(r["history_count"],2)

    def test_restart(self):
        publish(self.db,[self.row])
        self.assertFalse(publish(self.db,[self.row])["candidates"])

    def test_interruption(self):
        with self.assertRaises(ValueError),self.db:
            publish(self.db,[self.row,dict(self.cancel,prior="other")])
        self.assertEqual(self.db.execute("SELECT count(*) FROM history").fetchone()[0],0)

    def test_incompatible(self):
        publish(self.db,[self.row])
        with self.assertRaises(ValueError):
            publish(self.db,[dict(self.row,values={})])

    def test_no_regression(self):
        publish(self.db,[self.row,self.cancel])
        with self.assertRaises(ValueError):
            publish(self.db,[self.row])
