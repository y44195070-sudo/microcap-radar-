import unittest
from report_ui import HERE,render,key,metrics,report

class Reports(unittest.TestCase):
    def test_snapshot(self):
        with self.assertRaises(ValueError):
            render(b"{}")

    def test_notes(self):
        rows=[s.split("\t") for s in (HERE/"report_notes.tsv").read_text(encoding="utf-8").splitlines()]
        self.assertEqual(len({x[0] for x in rows}),22)
        for x in rows:
            self.assertEqual(len(x),6)
            self.assertTrue(all(x))

    def test_distinct_instruments(self):
        self.assertNotEqual(*[key(dict(source="046738",state="issue",topic=t)) for t in ("note","n/warrant/Oct")])

    def test_values(self):
        self.assertEqual(metrics(dict(values={"weekly_usd":"101,250","limit":None},before={"weekly_usd":"168,750"})),
                         [("매주 상환액","$168,750 → $101,250")])

    def test_history_filter(self):
        base=dict(cik="1",symbol="CDT",source="046738",known="2026-10-13T00:00:00Z",title="Test",
                  level="중요",values={},url="https://www.sec.gov/",topic="bond")
        html=report(1,base,["<bad>","fact","if","risk","view"],
                    [base,dict(base,source="055646",known="2026-12-07T01:00:00Z"),dict(base,cik="2",source="013841")])
        for s in ("<bad>","055646","013841"):
            self.assertNotIn(s,html)
        self.assertIn("&lt;bad&gt;",html)
        self.assertIn("2026.10.13 09:00",html)
        self.assertEqual(html.count("미확인"),4)
