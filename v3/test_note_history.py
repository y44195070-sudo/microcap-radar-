import unittest
from unittest.mock import patch
from note_history import history, original, revised, collect


class NoteHistory(unittest.TestCase):
    def setUp(self):
        self.first = dict(cik="0000000001",issued_on="2026-09-17",holder="X, LP",
                          original_principal=100,known="2026-09-17T13:21:44Z",
                          captured="2026-12-16T11:10:11Z",role="original",source="a")
        self.change = dict(self.first,role="change",source="b",known="2026-12-14T11:02:17Z",
                           captured="2026-12-16T10:44:48Z",effective="2026-12-07")
        self.events = [self.change,self.first]
        self.cut = "2026-12-16T11:10:12Z"

    def test_disclosure_boundary(self):
        for cut,n in [("2026-09-17T13:21:43Z",0),("2026-12-07T15:00:00Z",1),
                      ("2026-12-14T20:02:16+09:00",1),("2026-12-14T20:02:17+09:00",2)]:
            self.assertEqual(history(self.events,cut,captured=False),[self.first,self.change][:n])

    def test_observation_boundary(self):
        self.assertEqual(history(self.events,"2026-12-16T10:50:00Z"),[])
        self.assertEqual(history(self.events,self.cut),[self.first,self.change])

    def test_mismatch(self):
        for key in ("holder","cik","issued_on","original_principal"):
            with self.subTest(key=key),self.assertRaises(ValueError):
                history([self.first,dict(self.change,**{key:"other"})],self.cut)

    def test_no_duplicate_or_tie(self):
        for v in [self.first,dict(self.change,source="a"),dict(self.change,known=self.first["known"])]:
            with self.assertRaises(ValueError):
                history([self.first,v],self.cut)

    def test_repeat_change(self):
        with patch("note_history.resolve",return_value=self.events[::-1]),patch(
                "note_history.seeds",return_value=[self.first]):
            b=collect({"reports":[dict(v,kind="note",symbol="T") for v in self.events]},None)
        self.assertEqual((len(b["pending"]),b["linked"]),(2,[]))

    def test_incomplete(self):
        with self.assertRaises(ValueError):
            original("Third Closing On September 17, 2026","")

    def test_split_order(self):
        p="amendment to the Third Note removal of the Share Cap true-up mechanism"
        n=("after giving effect to the Company’s 1-for-50 reverse share split "
           "of the Ordinary Shares effective on October 9, 2026")
        t=dict(self.change,issued_on="September 17, 2026",effective="December 7, 2026",floor="0.10")
        self.assertEqual(revised(p,n,t)["split_ratio"],50)
        for bad in (n.replace("October","August"),n+" “Share Cap”",n.replace("50","1")):
            with self.assertRaises(ValueError):
                revised(p,bad,t)
