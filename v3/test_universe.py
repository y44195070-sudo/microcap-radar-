import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from universe import build,tier,resolve

class TestUniverse(unittest.TestCase):
    def test_limit(self):
        self.assertEqual([tier(x,20) for x in (None,0,20,21)],['unknown','unknown','candidate','above'])

    def test_roles(self):
        with TemporaryDirectory() as d:
            sec,world,idx=[Path(d)/n for n in ('sec','world','idx')]
            sec.write_text(json.dumps({'data':[[1,'Alpha','A','NYSE'],[1,'Alpha','AA','NYSE'],[2,'Beta','B','Nasdaq'],[3,'ZZ','Z','OTC']]}))
            world.write_text('Symbol,Name,marketcap\nA,Alpha Inc,10\nB,Wrong Inc,20\n')
            a='0000000001-26-000001'
            idx.write_text(''.join(f'{i}|company|4|20261216|edgar/data/{i}/{a}.txt\n' for i in (1,2,1)))
            data=build(sec,world,idx)
            self.assertEqual(data['stats']['issuers'],2)
            self.assertEqual(len(data['events']),1)
            self.assertEqual(data['companies'][2]['tier'],'unknown')
            self.assertTrue(data['events'][a]['role_check'])
            xml=f'<feed><entry><title>4 - Alpha (0000000001) (Reporting)</title><id>accession-number={a}</id></entry><entry><title>4 - Beta (0000000002) (Issuer)</title><id>accession-number={a}</id></entry></feed>'
            resolve(data,xml)
            self.assertEqual(data['events'][a]['subject'],2)
            self.assertEqual(data['events'][a]['subject_tier'],'unknown')
