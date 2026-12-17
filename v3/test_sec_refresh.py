import unittest
from filing_text import effect_fields
from sec_refresh import compare,collect

class RefreshTests(unittest.TestCase):
    def setUp(self):
        self.r=dict(cik="0000000001",symbol="TEST",filed="2026-12-15",
                    accepted="2026-12-15T15:00:00Z",form="6-K",source="a",digest="hash")
        self.prior=dict(start="2026-12-14",end="2026-12-15",reports=[self.r])

    def check_rows(self,rows,prior=None):
        return compare(rows,prior or self.prior,"2026-12-14","2026-12-16")

    def test_backfill(self):
        result=self.check_rows([self.r,dict(self.r,source="b"),
                                dict(self.r,source="c",filed="2026-12-16",accepted="2026-12-16T12:00:00Z")])
        self.assertEqual([x["stage"] for x in result],["new","backfill","unchanged"])
        self.assertEqual([x["provisional"] for x in result],[True,False,False])

    def test_intraday(self):
        prior=dict(self.prior,mode="collection_only")
        self.assertEqual(self.check_rows([self.r,dict(self.r,source="b")],prior)[0]["stage"],"new")

    def test_bad_overlap(self):
        for rows in [[],[self.r,self.r],[dict(self.r,digest="other")],[dict(self.r,symbol="B")]]:
            with self.assertRaises(ValueError):
                self.check_rows(rows)

    def test_bad_baseline(self):
        for change in [dict(failed=["a"]),dict(complete=False),dict(queued=4)]:
            with self.assertRaises(ValueError):
                collect(None,dict(self.prior,**change),"2026-12-14")

    def test_effect_parent(self):
        xml=b"""<edgarSubmission><submissionType>EFFECT</submissionType><testOrLive>LIVE</testOrLive>
        <effectiveData><finalEffectivenessDispDate>2026-12-15</finalEffectivenessDispDate>
        <accessionNumber>0001493152-26-056633</accessionNumber><submissionType>POS AM</submissionType>
        <filer><cik>1</cik><fileNumber>333-1</fileNumber></filer></effectiveData></edgarSubmission>"""
        r=effect_fields(xml,"0000000001","333-1")
        self.assertIsNone(r["stated_time"])
        self.assertEqual(r["parent"],"0001493152-26-056633")
        for orig,new in [(b"LIVE",b"TEST"),(b"056633",b"bad"),(b"POS AM",b"UNKNOWN"),
                         (b"<filer>",b"<filer><form>F-3</form>")]:
            with self.assertRaises(ValueError):
                effect_fields(xml.replace(orig,new),"0000000001","333-1")
