import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from cap_audit import reconcile, listing, canonical, backfill

class TestCaps(unittest.TestCase):
    def match(self,prices,old='unknown',name='Alpha Ltd'):
        c=dict(symbols=['A-A','A-B'],tier=old,name='Alpha Inc.',estimate_usd=None)
        d=dict(companies={1:c},events={'a':dict(links={1:old},role_check=True)},limit_usd=20,stats={})
        reconcile(d,{s:(name,'Tech',p) for s,p in zip(['A.A','A.B'],prices)})
        self.assertEqual(d['events']['a']['links'][1],c['tier'])
        return c

    def test_pair(self):
        self.assertEqual(self.match([19,20])['tier'],'candidate')
        self.assertIsNone(self.match([19,20])['estimate_usd'])
        self.assertEqual(self.match([20,21])['hold'],'multiple_caps')

    def test_conflict(self):
        self.assertEqual(self.match([22],'candidate')['hold'],'threshold_conflict')
        self.assertEqual(self.match([18],'above')['tier'],'unknown')

    def test_identity(self):
        self.assertEqual(self.match([10],name='Alpha Energy')['hold'],'identity_review')
        self.assertNotEqual(canonical('Alpha II'),canonical('Alpha III'))

    def test_null(self):
        for p in (False,None,0,-1,'4'):
            self.assertEqual(self.match([p])['hold'],'invalid_cap')

    def test_listing(self):
        with TemporaryDirectory() as t:
            p=Path(t)/'1'
            prefix='index:"stocks",main:"s",count:500,page:1,data:{columns:["s","n","industry","marketCap"],rows:'
            p.write_text(prefix+'[["A","Alpha","Tech"]]},resultsCount:1,')
            self.assertIsNone(listing(Path(t))[0]['A'][2])
            p.write_text(prefix+'[["A","Alpha","Tech",2],["A","Alpha","Tech",2]]},resultsCount:2,')
            with self.assertRaises(ValueError):
                listing(Path(t))

    def test_wrong_archive(self):
        with TemporaryDirectory() as t:
            (Path(t)/'a-index.htm').write_text('<title>EDGAR Filing Documents for b</title>')
            r=dict(rows={'a':dict(status='missing',form='DRS')})
            backfill({},r,Path(t))
            self.assertEqual(r['unresolved'],1)
