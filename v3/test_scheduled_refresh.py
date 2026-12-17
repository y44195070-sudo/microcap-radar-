from unittest import TestCase
from unittest.mock import patch
from scheduled_refresh import check_pair,version,sha,encode


class Gate(TestCase):
    def setUp(self):
        entry=dict(symbol="ABC",cik="123",expected=1)
        r=dict(cik="123",source="a",digest="x",filed="2026-12-16")
        self.inv=dict(start="2026-12-14",end="2026-12-16",last_index="t",complete=True,
                      issuers=[entry],queued=1,reports=[r])
        self.feed=dict(end="2026-12-16",observed="t",failed=[],blocked=[],engine=version(),
                       queued=1,reports=[r],inventory_hash=sha(encode(self.inv)))
        mock=patch("scheduled_refresh.seeds",return_value=[entry])
        mock.start()
        self.addCleanup(mock.stop)

    def test_complete(self):
        check_pair(self.feed,self.inv)

    def test_missing_issuer(self):
        inv=dict(self.inv,issuers=[])
        with self.assertRaises(ValueError):
            check_pair(dict(self.feed,inventory_hash=sha(encode(inv))),inv)

    def test_failed(self):
        for changed in [dict(failed=["a"]),dict(blocked=["b"]),dict(observed="old"),dict(engine="old")]:
            with self.assertRaises(ValueError):
                check_pair(dict(self.feed,**changed),self.inv)

    def test_wrong_documents(self):
        with self.assertRaises(ValueError):
            check_pair(dict(self.feed,reports=[dict(self.feed["reports"][0],digest="new")]),self.inv)

    def test_duplicate(self):
        with self.assertRaises(ValueError):
            check_pair(dict(self.feed,queued=2,reports=self.feed["reports"]*2),self.inv)
