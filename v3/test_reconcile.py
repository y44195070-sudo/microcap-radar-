import json
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from urllib.error import HTTPError
from reconcile import category, corroborate, run, select, validate
from transport import Store

C="0000000001"
ACC="0000000001-26-000001"
S=dict(cik=C,symbol="DEMO",venue="Nasdaq")
DAY="2026-12-15"
AT="2026-12-15T15:00:00Z"
END="2026-12-16T06:00:00Z"


class Feed:
    def __init__(self):
        self.used={}
        self.ts=END
        self.d=dict(cik=C,tickers=["DEMO"],exchanges=["Nasdaq"],
                    filings=dict(files=[],recent=dict(accessionNumber=[ACC],form=["6-K"],
                    filingDate=[DAY],acceptanceDateTime=[AT],primaryDocument=["main.htm"])))

    def request(self,key,url):
        self.used[key]=dict(received=self.ts)
        if key.startswith("doc_"):
            raise OSError("missing")
        return json.dumps(self.d).encode()


class Reconciliation(TestCase):
    def setUp(self):
        self.st=Feed()

    def read(self):
        return select(self.st,S,DAY,DAY)

    def test_forms(self):
        for form in ("8-K/A","3/A","SC TO-I/A","POS AM"):
            self.assertEqual(category(form),"amendment")
        self.assertEqual(category("EFFECT"),"effectiveness")
        self.assertEqual(category("RW"),"withdrawal_request")
        self.assertEqual(category("6-K"),"filing")

    def test_identity(self):
        self.st.d["tickers"]=["OLD"]
        with self.assertRaises(ValueError):
            self.read()

    def test_ragged(self):
        self.st.d["filings"]["recent"]["form"].clear()
        with self.assertRaises(ValueError):
            self.read()

    def test_open_us_day(self):
        self.st.ts="2026-12-16T03:00:00Z"
        with self.assertRaises(ValueError):
            self.read()

    def test_archive_overlap(self):
        self.st.d["filings"]["files"]=[dict(filingTo=DAY)]
        with self.assertRaises(ValueError):
            self.read()

    def test_date_boundary(self):
        self.assertEqual(len(self.read()[1]),1)
        self.assertFalse(select(self.st,S,"2026-12-14","2026-12-14")[1])

    def test_no_identity_in_detail(self):
        with self.assertRaises(ValueError):
            corroborate("unrelated",C,ACC,"6-K","a",{})

    def test_no_rows(self):
        with self.assertRaises(ValueError):
            corroborate("EDGAR Filing Documents for "+ACC,C,ACC,"6-K","a",dict(kind="EX-1"))

    def test_bad_acceptance(self):
        with self.assertRaisesRegex(ValueError,"acceptance mismatch"):
            validate(b"<ACCEPTANCE-DATETIME>20261215100001\n",self.read()[1][0],self.st)

    def test_missing_not_success(self):
        r=run(":memory:",self.st,DAY,DAY,[S])
        self.assertIsNone(r["issuers"][0]["last_success"])
        self.assertEqual(r["complete"],0)

    def test_no_false_success(self):
        with TemporaryDirectory() as tmp:
            db=tmp+"/test.db"
            first=run(db,self.st,"2026-12-14","2026-12-14",[S])
            self.st.d["cik"]="2"
            bad=run(db,self.st,"2026-12-14","2026-12-14",[S])
            self.assertEqual(first["complete"],1)
            self.assertEqual(bad["complete"],0)
            self.assertEqual(bad["issuers"][0]["last_success"],END)

    def test_retry(self):
        calls=[]
        def remote(url,body,ua):
            calls.append(url)
            if len(calls)<3:
                raise HTTPError(url,503,"busy",None,None)
            return b"ok",{}
        with TemporaryDirectory() as tmp,patch.dict("os.environ",SEC_USER_AGENT="test"),patch("transport.time.sleep"):
            self.assertEqual(Store(tmp,True,remote).request("demo","https://data.sec.gov/demo"),b"ok")
        self.assertEqual(len(calls),3)

    def test_bad_window(self):
        with self.assertRaises(ValueError):
            run(":memory:",self.st,DAY,"2026-12-14",[S])
