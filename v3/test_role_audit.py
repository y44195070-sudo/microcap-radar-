import hashlib
import unittest
from role_audit import audit

ACC='0000000001-26-000009'
INDEX=''.join(f'{c}|Name|4|20261216|edgar/data/{c}/{ACC}.txt\n' for c in (1,2)).encode()

def feed(c=1, role='Issuer',form='4'):
    return f"""<feed xmlns="http://www.w3.org/2005/Atom"><entry>
<title>{form} - Name ({c:010d}) ({role})</title>
<link href="https://www.sec.gov/Archives/edgar/data/{c}/000000000126000009/{ACC}-index.htm"/>
<summary>&lt;b&gt;Filed:&lt;/b&gt; 2026-12-16</summary>
<category term="{form}"/><id>urn:tag:sec.gov,2008:accession-number={ACC}</id>
</entry></feed>"""

class TestRoles(unittest.TestCase):
    def setUp(self):
        self.data=dict(events={ACC:dict(role_check=True,links={1:'candidate',2:'above'},form='4',filed='20261216')},
            companies={1:dict(symbols=['AAA'])},stats=dict(candidate_links=1),
            hashes=dict(index=hashlib.sha256(INDEX).hexdigest()))

    def status(self,*pages):
        return audit(self.data,INDEX,pages)['rows'][ACC]['status']

    def test_replay(self):
        self.assertEqual(self.status(feed(),feed(),feed(2,'Reporting')),'verified')

    def test_wrong_target(self):
        self.assertEqual(self.status(feed(1,'Reporting'),feed(2)),'excluded')

    def test_conflict(self):
        for order in ((1,2),(2,1)):
            self.assertEqual(self.status(*map(feed,order)),'conflict')

    def test_missing(self):
        self.assertEqual(self.status(feed(1,'Reporting')),'missing')
        self.assertEqual(self.status(feed(2,'Filed by')),'missing')

    def test_mismatches(self):
        for bad in [feed(role='Subject'),feed(form='4/A'),feed().replace('12-16','12-15'),feed().replace('www.sec.gov','example.org')]:
            self.assertEqual(self.status(bad),'mismatch')
        self.assertEqual(self.status(feed(3)),'index_mismatch')

    def test_subject(self):
        self.data['events'][ACC]['form']='144'
        self.assertEqual(self.status(feed(1,'Subject','144')),'verified')

    def test_changed_index(self):
        with self.assertRaises(ValueError):
            audit(self.data,INDEX+b' ',[feed()])

    def test_filer_and_unknown(self):
        self.data['events'][ACC].update(form='8-K',role_check=False)
        self.assertEqual(self.status(feed(1,'Filer','8-K')),'verified')
        self.data['events'][ACC].update(form='UNKNOWN')
        self.assertEqual(self.status(feed(1,'Filer','UNKNOWN')),'mismatch')

    def test_replay_queue(self):
        from role_audit import pending
        result=audit(self.data,INDEX,[feed(),feed()])
        self.assertEqual(list(pending(result,{})),[ACC])
        self.assertEqual(pending(result,{ACC}),{})
        self.assertEqual(pending(audit(self.data,INDEX,[feed(),feed(2)]),{}),{})
