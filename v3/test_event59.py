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

class Material(unittest.TestCase):
 def read(self,text,form='6-K'):
  return analyze(a,dict(r,form=form),sample(text).replace(b'8-K',form.encode()))
 def test_business(self):
  self.assertEqual(self.read('We signed a supply agreement')['category'],'계약')
  self.assertEqual(self.read('We entered into a credit agreement')['category'],'조달')
  self.assertEqual(self.read('Company issued and sold 1,000 shares of common stock')['category'],'공급')
  self.assertIsNone(self.read('Company has not signed a supply agreement'))
  self.assertIsNone(self.read('Previously entered into a loan agreement'))
 def test_listing(self):
  self.assertIsNone(self.read('We have not regained compliance with Nasdaq'))
  for t in ['Company regained compliance with Nasdaq','We received a notice of deficiency under the minimum bid price requirement','Issuer received a delisting determination']:
   x=self.read(t)
   self.assertEqual((x['category'],x['signal']),('상장','유보'))
   self.assertIn(t,x['facts'][1][1])
 def test_heading(self):
  t='Item 3.01 Notice of Delisting or Failure to Satisfy a Continued Listing Rule'
  self.assertIsNone(self.read(t,'8-K'))
  self.assertIsNone(self.read('See '+t,'8-K'))
  x=analyze(a,r,sample('').replace(b'See attached',t.encode()))
  self.assertEqual(x['title'],'상장 요건·상장폐지 관련 보고')
 def test_earnings(self):
  x=self.read('Issuer reports financial results. It signed a supply agreement.')
  self.assertEqual(x['category'],'실적')
  self.assertIn('사업 계약',x['summary'])
 def test_revisit(self):
  rows={a:dict(r,screen59='manual')}
  enrich({'rows':rows},lambda *_:sample('We signed a supply agreement'),{})
  self.assertNotIn('screen59',rows[a])
  self.assertEqual(rows[a]['analysis']['category'],'계약')
  del rows[a]['analysis']
  rows[a]['screen59']='manual'
  enrich({'rows':rows},lambda *_:self.fail(),{})
  self.assertNotIn('analysis',rows[a])

class Revisit72(unittest.TestCase):
 def test_backlog(self):
  row=dict(r,screen59='manual',review64=3)
  enrich({'rows':{a:row}},lambda *_:sample('We have news').replace(b'See attached',b'Item 2.06 Material Impairments'),{})
  self.assertEqual(row['analysis']['title'],'자산 가치 손상 관련 보고')
  self.assertNotIn('screen59',row)
 def test_limits(self):
  row=dict(r,screen59='manual',review64=3)
  calls=[]
  def getter(*_):
   calls.append(1)
   return sample('See Item 2.06 Material Impairments')
  for i in range(3):enrich({'rows':{a:row}},getter,{})
  self.assertEqual(len(calls),1)
  self.assertNotIn('analysis',row)
 def test_evidence(self):
  for form,msg,cat in [('6-K','Issuer appoints new Chief Financial Officer','인사'),('S-8','2026 Equity Incentive Plan','공급'),('8-K','Item 4.02 Non-Reliance on Previously Issued Financial Statements','재무')]:
   raw=sample('').replace(b'8-K',form.encode()).replace(b'See attached',msg.encode())
   data=analyze(a,dict(r,form=form),raw)
   self.assertEqual(data['category'],cat)
   self.assertIn(msg,data['facts'][1][1])
   self.assertEqual(data['signal'],'유보')
  for msg in ['The company has not appointed a CFO','Previously announced the completion of the merger','If the Company repurchased 50 shares','Item 8.01 Other Events']:
   self.assertIsNone(analyze(a,r,sample(msg)))
