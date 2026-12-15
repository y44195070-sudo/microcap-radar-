import unittest

from backfill import audit, compare, evidence, times
from statement_review import cell, read_table, reconcile
from transport import sha

C = "0000000001"
A = "0000000001-26-000001"
D = dict(primary="one.htm", form="6-K", filed="2026-01-01",
         accepted="2026-01-01T01:00:00Z")
RAW = f"""<SEC-DOCUMENT>
ACCESSION NUMBER: {A}
CENTRAL INDEX KEY: {C}
PUBLIC DOCUMENT COUNT: 1
<DOCUMENT>
<TYPE>6-K
<SEQUENCE>1
<FILENAME>one.htm
<TEXT><p>Net proceeds</p><script>resale</script></TEXT>
</DOCUMENT>
</SEC-DOCUMENT>""".encode()
B = dict(opening=10, change=-1, closing=9, operating=-5, cash=9)


class BackfillTests(unittest.TestCase):
    def test_hidden(self):
        row = audit(RAW, C, A, D)
        self.assertEqual(row["parts"][0]["mentions"], {"net_proceeds": [0, 12]})

    def test_wrong_primary(self):
        self.assertEqual(audit(RAW, C, A, D | {"primary": "two"})["parts"], [])

    def test_partial(self):
        raw = RAW.replace(b"COUNT: 1", b"COUNT: 2")
        self.assertEqual(audit(raw, C, A, D)["status"], "quarantine")

    def test_comparison_preserves_quarantine(self):
        x = compare(RAW, b"Net proceeds", C, A, D)
        self.assertTrue(x["same_visible"])
        self.assertEqual(x["status"], "quarantine")

    def test_changed(self):
        self.assertFalse(compare(RAW, b"Net loss", C, A, D)["same_visible"])

    def test_other_company(self):
        self.assertRaises(ValueError, compare, RAW, b"x", "0000000002", A, D)

    def test_future(self):
        self.assertRaises(ValueError, times, D, dict(received="2026-01-02T00:00:00Z"),
                          D["filed"], "2026-01-01T23:59:59Z")

    def test_before_acceptance(self):
        self.assertRaises(ValueError, times, D, dict(received="2026-01-01T00:00:00Z"),
                          D["filed"], "2026-01-01T23:59:59Z")

    def test_mentions_only(self):
        text = "no equity line or warrants outstanding"
        x = evidence({}, text)
        self.assertEqual(set(x["mentions"]), {"equity_line", "warrant"})
        self.assertNotIn("supply", x)

    def test_column(self):
        t = "x $ 5 $ (1,234 ) $ 7"
        n, (i, j) = cell(t, "x", 1)
        self.assertEqual((n, t[i:j]), (-1234, "(1,234 )"))

    def test_missing(self):
        self.assertRaises(ValueError, cell, "x - 5", "x", 1)

    def test_repeated(self):
        self.assertRaises(ValueError, cell, "x 3 x 4", "x", 0)

    def test_decimal(self):
        self.assertRaises(ValueError, cell, "x 1.3", "x", 0)

    def test_cash_bridge(self):
        self.assertRaises(ValueError, reconcile, B | {"change": 1})

    def test_restricted(self):
        self.assertRaises(ValueError, reconcile, B | {"restricted": 2})
        reconcile(B | {"restricted": 2, "cash": 7})

    def test_fx(self):
        reconcile(B | {"change": -2, "fx": 1, "restricted": 1, "cash": 8})

    def test_table(self):
        t = "USD H1 a 10 b (1) c 9 d (5) e 9"
        spec = dict(hash=sha(t.encode()), labels=dict(zip(B, "abcde")), scale=1000,
                    column=0, unit="USD", start="2026-01-01", end="2026-06-30",
                    headers=["USD", "H1"])
        x = read_table(t, spec, "2026-07-02", "2026-12-14")
        self.assertEqual(x["values"]["operating"], -5000)
        self.assertTrue(x["history"]["over_120d"])
        self.assertIsNone(x["current_cash"])
        self.assertRaises(ValueError, read_table, t+"!", spec, "2026-07-02", "2026-12-14")
        self.assertRaises(ValueError, read_table, t, spec, "2026-07-02", "2026-07-01")

    def test_alternate_url(self):
        from backfill import locate
        from tempfile import TemporaryDirectory
        from transport import Store
        with TemporaryDirectory() as root:
            st = Store(root)
            records = st.root / "records"
            records.mkdir()
            (records / f"alt_{C}_{A}.json").touch()
            self.assertEqual(locate(st, C, A)[1],
                             f"https://www.sec.gov/Archives/edgar/data/1/{A}.txt")
            (records / f"doc_{C}_{A}.json").touch()
            self.assertTrue(locate(st, C, A)[0].startswith("doc_"))
