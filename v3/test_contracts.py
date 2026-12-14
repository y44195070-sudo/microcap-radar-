"""Synthetic controls only. No downloads."""
import copy
import unittest
from contracts import build, prior_or_candidate, validate_short_interest

ID='0000000001:A'
DATE='2026-10-30T20:00:00Z'
CUT='2026-10-31T00:00:00Z'
URL='https://www.sec.gov/Archives/edgar/data/1/synthetic.htm'
F=dict(metric='os',unit='shares',value=100,state='FACT',as_of=DATE,known_at=DATE,
       retrieved_at=CUT,source='sec',url=URL,source_id='TEST',sha256='a'*64,reason=None,method=None)
ROW=dict(security_id=ID,ticker='DEMO',facts=[F])
SI={'symbolCode':'DEMO','settlementDate':'2026-11-30','currentShortPositionQuantity':0}

def snap(**kwargs):
    return build([dict(ROW,facts=[dict(F,**kwargs)])],CUT,[ID],[kwargs.get('metric','os')])

class Controls(unittest.TestCase):
    def test_offset(self):
        snap(known_at='2026-10-30T16:00:00-04:00')
    def test_future(self):
        for k in ['known_at','retrieved_at','as_of']:
            with self.subTest(k=k),self.assertRaises(ValueError):snap(**{k:'2026-11-01T01:00:00Z'})
    def test_no_timezone(self):
        with self.assertRaises(ValueError):snap(known_at='2026-10-30T20:00:00')
    def test_missing_evidence(self):
        for k in ['source_id','url','sha256','source']:
            with self.subTest(k=k),self.assertRaises(ValueError):snap(**{k:None})
    def test_untrusted(self):
        with self.assertRaises(ValueError):snap(url='https://sec.gov.invalid/file')
    def test_estimate_method(self):
        with self.assertRaises(ValueError):snap(state='ESTIMATE')
        snap(state='ESTIMATE',method='synthetic v1')
    def test_invalid_numbers(self):
        for v in [-1,True,float('nan'),float('inf'),None,'100']:
            with self.subTest(v=v),self.assertRaises(ValueError):snap(value=v)
    def test_no_fake_ctb(self):
        with self.assertRaises(ValueError):snap(metric='ctb',unit='pct_year')
    def test_unknown(self):
        row={k:None for k in F}
        row.update(metric='borrow',unit='shares',state='UNKNOWN',reason='no observation',retrieved_at=CUT)
        snap(**row)
        for bad in [dict(value=0),dict(reason=None)]:
            with self.assertRaises(ValueError):snap(**(row|bad))
    def test_outcome(self):
        for k in ['label','outcome','sealed']:
            with self.assertRaises(ValueError):build([ROW|{k:1}],CUT,[ID],['os'])
            with self.assertRaises(ValueError):snap(**{k:1})
    def test_universe(self):
        for rows in ([],[ROW,ROW],[dict(ROW,facts=[])],[dict(ROW,facts=[F,F])]):
            with self.assertRaises(ValueError):build(rows,CUT,[ID],['os'])
    def test_wrong_unit(self):
        with self.assertRaises(ValueError):snap(unit='USD')
    def test_short_volume_not_position(self):
        with self.assertRaises(ValueError):
            snap(metric='si',source='finra',source_id='CNMSshvol/DEMO',
                 url='https://cdn.finra.org/equity/regsho/daily/CNMSshvol20261030.txt')
    def test_short_date(self):
        for rr in [[],[SI,SI],[SI|{'settlementDate':'2020-04-15'}],[SI|{'currentShortPositionQuantity':None}]]:
            with self.assertRaises(ValueError):validate_short_interest(rr,'2026-11-30')
        self.assertEqual(validate_short_interest([SI],'2026-11-30'),{'DEMO'})
    def test_deterministic(self):
        self.assertEqual(snap(),snap())
        self.assertNotEqual(snap()['id'],snap(value=101)['id'])

class Deploy(unittest.TestCase):
    def setUp(self):
        self.new=snap()
        self.downloaded=copy.deepcopy(self.new)
        self.plan={k:[(ID,'os')] for k in ('home','rankings','discovery','detail')}
        self.views={k:dict(id=self.new['id'],cutoff=CUT,cells=[[ID,'DEMO','os',100,'shares','FACT',DATE,'TEST']])
                    for k in self.plan}
    def check(self,ok=False):
        candidate,status,_=prior_or_candidate('prior',self.new,self.downloaded,self.views,self.plan)
        self.assertEqual(status,'VERIFIED' if ok else 'BLOCKED')
        self.assertEqual(candidate,self.new if ok else 'prior')
    def test_match(self):self.check(True)
    def test_legacy_date(self):
        self.views['home']['cells'][0][6]='2026-10-22T20:00:00Z'
        self.check()
    def test_fixed_card(self):
        self.views['detail']['cells'][0][3]=999
        self.check()
    def test_wrong_release(self):
        self.views['rankings']['id']='old'
        self.check()
    def test_missing_tab(self):
        del self.views['discovery']
        self.check()
    def test_wrong_response(self):
        self.downloaded['body']['by_id'][ID]['ticker']='OTHER'
        self.check()
    def test_bad_snapshot(self):
        self.new['body']['cutoff']=DATE
        self.check()

if __name__=='__main__':
    unittest.main()
