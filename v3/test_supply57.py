import unittest
from supply_screen57 import analyze,enrich
A='0000000001-26-000001'
R=dict(cik=123,form='8-K',filed='20261216')
def sample(t,f='8-K'):
    return f"""ACCESSION NUMBER: {A}
CONFORMED SUBMISSION TYPE: {f}
FILED AS OF DATE: 20261216
 CENTRAL INDEX KEY: 0000123
</SEC-HEADER><DOCUMENT><TYPE>{f}
<TEXT><html><head><title>We issued 123 common shares</title></head><body>
<ix:hidden>We issued 200 common shares.</ix:hidden>United States Securities and Exchange Commission. Current Report. Other Events. Financial information.
{t}</body></html></TEXT></DOCUMENT><DOCUMENT>We issued 333 common shares</DOCUMENT>""".encode()
def read(t,f='8-K'):
    return analyze(A,dict(R,form=f),sample(t,f))
class Supply(unittest.TestCase):
    def test_issue(self):
        r=read('The Company issued and sold <b>1,500</b> shares of Class A common stock.')
        self.assertEqual(r['facts'][0],['발행 언급량','1,500주'])
    def test_no_false_positive(self):
        self.assertEqual(read('We issued 20 warrants')['kind'],'terms57')
        for s in ('If we issued 300 common shares','We may issue 230 common shares','We issued 500 shares of preferred stock','Meeting notice'):
            self.assertIsNone(read(s))
    def test_resale(self):
        for f in ('S-1/A','F-1','424B3'):
            self.assertEqual(read('Resale of warrants. We issued 200 common shares.',f)['kind'],'resale57')
    def test_terms(self):
        r=read('Convertible notes with variable conversion price, 90% of VWAP. Full ratchet. Warrants at an exercise price of $0.20.','6-K')
        self.assertEqual(r['kind'],'terms57')
        for k in ('워런트','변동가','가격 재조정','행사가·전환가','전환증권'):self.assertIn(k+' 원문',dict(r['facts']))
    def test_facility(self):
        for s in ('At-the-market offering up to $30 million','Equity line of credit'):
            self.assertEqual(read(s,'424B5')['kind'],'facility57')
    def test_registration(self):
        for f in ('S-3','F-3/A'):self.assertEqual(read('We issued 500 common shares',f)['kind'],'register57')
    def test_identity(self):
        for bad in (b'0000124',b'0000123\n CENTRAL INDEX KEY: 0000124'):
            with self.assertRaises(ValueError):analyze(A,R,sample('').replace(b'0000123',bad))
        for key,val in [('filed','20261217'),('form','6-K')]:
            with self.assertRaises(ValueError):analyze(A,{**R,key:val},sample(''))
    def test_retry_and_cache(self):
        d={'rows':{A:dict(R)}}
        enrich(d,lambda *_:b'bad')
        self.assertNotIn('analysis',d['rows'][A])
        enrich(d,lambda *_:sample('The Company issued 15 common shares'))
        self.assertEqual(d['rows'][A]['analysis']['kind'],'issued57')
        enrich(d,lambda *_:b'bad')
        self.assertEqual(d['rows'][A]['tries57'],1)
