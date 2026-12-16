import unittest
from deal_links import reconcile_units, key, build, one


class TestLinks(unittest.TestCase):
    def compute(self, **changes):
        values = dict(units=100, issued=35, early=25, original=90, remaining=65,
                      warrants=100, terms=dict(strike="0.72", floor="0.06", factor="1.5"),
                      limits=dict(floor="0.06", cash="1,200", maximum="1,800"))
        return reconcile_units(**dict(values, **changes))

    def test_alternatives(self):
        result = self.compute()
        self.assertEqual(result["scenarios"], dict(cash=1200, alternative=1800))
        self.assertEqual(result["issued"] + result["remaining"], result["units"])

    def test_double_count(self):
        for k in ("issued","early","original","remaining","warrants","units"):
            with self.subTest(k=k), self.assertRaises(ValueError):
                self.compute(**{k:125})

    def test_mismatch(self):
        for change in (dict(floor="0.05"),dict(cash="1201"),dict(maximum="3000")):
            with self.assertRaises(ValueError):
                self.compute(limits=dict(dict(floor="0.06",cash="1200",maximum="1800"),**change))

    def test_registration(self):
        r = dict(cik="0000000001",kind="ceiling")
        t = ("333-111111 securities purchase agreement dated March 1, 2026 "
             "We are offering 100 common units public offering price per Common Unit is $0.19.")
        self.assertEqual(key(r,t),key(r,t+" 333-111111"))
        with self.assertRaises(ValueError):
            key(r,t+" 333-222222")
        for old,new in [("100","101"),("March","April"),("0.19","0.18")]:
            self.assertNotEqual(key(r,t),key(r,t.replace(old,new)))
        self.assertNotEqual(key(r,t),key(dict(r,cik="0000000002"),t))

    def test_duplicate(self):
        r = dict(source="a",known="2026-12-15T01:01:01.000Z",kind="holding")
        with self.assertRaisesRegex(ValueError,"duplicate accession"):
            build([r,r],None)

    def test_two_matches(self):
        with self.assertRaises(ValueError):
            one("a","aa")
