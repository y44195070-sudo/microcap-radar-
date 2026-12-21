from monitor import roster,scan
import unittest
T='2026-12-17T07:00:00+00:00'

def page(n=1,role='Issuer',form='4',hour='08',c=123):
    a=f'0000000123-26-{n:06d}'
    e=f"""<entry><title>{form} - Alpha ({c:010}) ({role})</title>
    <id>accession-number={a}</id><category term="{form}"/>
    <updated>2026-12-17T{hour}:00:00Z</updated>
    <summary>&lt;b&gt;Filed:&lt;/b&gt; 2026-12-17</summary>
    <link href="https://www.sec.gov/Archives/edgar/data/{c}/{a.replace('-','')}/{a}-index.htm"/></entry>"""
    return ('<feed xmlns="http://www.w3.org/2005/Atom">'+100*e+'</feed>').encode()

class TestMonitor(unittest.TestCase):
    def setUp(self):
        self.c={123:['AAA']}
        self.old=scan(lambda _:page(),None,self.c,T)
    def step(self,p):
        return scan(lambda offset:page() if offset else p,self.old,self.c,'2026-12-17T09:00:00+00:00')
    def test_first(self):
        self.assertEqual(self.old['summary']['pending'],0)
        self.assertEqual(len(roster()),3544)
    def test_replay(self):
        self.old=self.step(page(2))
        self.assertEqual(self.old['summary']['added'],1)
        r=self.step(page(2))
        self.assertEqual((r['summary']['added'],r['summary']['pending']),(0,1))
    def test_late(self):
        self.assertEqual(self.step(page(2,hour='06'))['summary']['added'],0)
    def test_filters(self):
        for p in [page(2,'Reporting'),page(2,c=456),page(2,form='X')]:
            self.assertEqual(self.step(p)['summary']['added'],0)
        self.assertEqual(self.step(page(2,form='X'))['summary']['held'],1)
    def test_gap(self):
        with self.assertRaises(ValueError):
            scan(lambda _:page(2),self.old,self.c,T)
    def test_failure(self):
        with self.assertRaises(ValueError):
            self.step(b'<html/>')
    def test_split_conflict(self):
        p=page(2).replace(b'08:00:00Z',b'09:00:00Z',1)
        pages=[p,page(3),page(),page()]
        result=scan(lambda n:pages[n//100],self.old,self.c,T)
        self.assertEqual(result['summary']['added'],1)
        key='0000000123-26-000002'
        self.assertNotIn(key,result['rows'])
        self.assertNotIn(key,result['anchors'])
        self.assertEqual(len(result['held'][key]['variants']),2)
        self.old=result
        fixed=self.step(page(2))
        self.assertNotIn(key,fixed['held'])
        self.assertEqual(fixed['summary']['added'],1)
    def test_only_conflict(self):
        with self.assertRaises(ValueError):
            self.step(page().replace(b'08:00:00Z',b'09:00:00Z',1))
