import unittest
from event_reader59 import analyze,enrich,Path,json
a='0000065270-26-000076'
r=dict(cik=65270,filed='20261217',form='8-K',first_seen='2026')
def sample(text):
 return (f"""ACCESSION NUMBER: {a}
CONFORMED SUBMISSION TYPE: 8-K
FILED AS OF DATE: 20261217
CENTRAL INDEX KEY: 65270
</SEC-HEADER><DOCUMENT>
<TYPE>8-K
<TEXT>See attached</TEXT></DOCUMENT><DOCUMENT>
<TYPE>EX-99.1
<TEXT>{text}</TEXT></DOCUMENT>""").encode()
class Events(unittest.TestCase):
 def test_attach(self):
  x=analyze(a,r,sample('announces a reverse stock split'))
  self.assertEqual((x['category'],x['signal']),('병합','유보'))
  self.assertIsNone(analyze(a,r,sample('will not announce a reverse stock split')))
 def test_identity(self):
  with self.assertRaises(ValueError):analyze(a,dict(r,cik=100),sample(''))
 def test_review(self):
  data=enrich({'rows':{a:r.copy()}})
  self.assertTrue(data['rows'][a]['analysis']['verified'])
  reviews=json.loads(Path(__file__).with_name('reports59.json').read_bytes())
  self.assertEqual(len(reviews),99)
  self.assertEqual(sum(x['category']=='효력' for x in reviews.values()),9)
 def test_queue(self):
  row=r.copy()
  enrich({'rows':{a:row}},lambda *_:sample('nothing'),{})
  self.assertEqual(row['screen59'],'manual')
 def test_effect(self):
  xml='<XML><x><submissionType>EFFECT</submissionType><testOrLive>LIVE</testOrLive><effectiveData><submissionType>POS AM</submissionType><cik>65270</cik><fileNumber>333-12</fileNumber><finalEffectivenessDispDate>2026-12-17</finalEffectivenessDispDate></effectiveData></x></XML>'
  self.assertEqual(analyze(a,dict(r,form='EFFECT'),sample(xml).replace(b'8-K',b'EFFECT'))['signal'],'중립')
