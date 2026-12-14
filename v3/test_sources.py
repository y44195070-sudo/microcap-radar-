import unittest
from contracts import build
from test_contracts import F,ROW,CUT

def universe():
    return [dict(ROW,security_id=f'{i:010d}:A',ticker=f'TEST{i}') for i in range(1,38)]

class Sources(unittest.TestCase):
    def test_order_independent_37(self):
        rows=universe()
        ids=[r['security_id'] for r in rows]
        self.assertEqual(build(rows,CUT,ids,['os']),build(rows[::-1],CUT,ids,['os']))
    def test_missing_one(self):
        rows=universe()
        with self.assertRaises(ValueError):
            build(rows[1:],CUT,[x['security_id'] for x in rows],['os'])
    def test_duplicate_symbol(self):
        rows=universe()
        rows[1]['ticker']=rows[0]['ticker']
        with self.assertRaises(ValueError):
            build(rows,CUT,[x['security_id'] for x in rows],['os'])
    def test_finra_position(self):
        f=F|dict(source_id='consolidatedShortInterest/synthetic',source='finra',metric='si',
                 url='https://api.finra.org/data/group/otcMarket/name/consolidatedShortInterest')
        build([dict(ROW,facts=[f])],CUT,[ROW['security_id']],['si'])
        with self.assertRaises(ValueError):
            build([dict(ROW,facts=[f|dict(metric='daily_short_volume')])],CUT,[ROW['security_id']],['daily_short_volume'])
    def test_future_retrieval_unknown(self):
        f=dict.fromkeys(F)
        f.update(state='UNKNOWN',reason='missing',metric='os',unit='shares',retrieved_at='2027-01-01T00:00:00Z')
        with self.assertRaises(ValueError):
            build([dict(ROW,facts=[f])],CUT,[ROW['security_id']],['os'])
    def test_disallow_hypothetical_shares(self):
        f=F|dict(state='HYPOTHESIS',method='test')
        with self.assertRaises(ValueError):
            build([dict(ROW,facts=[f])],CUT,[ROW['security_id']],['os'])
