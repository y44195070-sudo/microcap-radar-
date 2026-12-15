import unittest

from index_audit import audit
from share_review import extract, terms


class TestShares(unittest.TestCase):
    def rows(self, t):
        return list(extract(t, "2026-11-30"))

    def test_date(self):
        t = "As of November 2, 2026, there were 1,222 shares of common stock, par value $0.01 per share, outstanding"
        self.assertEqual(self.rows(t)[0]["counts"], {"common": 1222})
        self.assertFalse(self.rows(t.replace("November", "December")))
        self.assertFalse(self.rows("pro forma " + t))

    def test_approx(self):
        t = "As of November 16, 2026, the Company had approximately 123,456 Ordinary Shares outstanding"
        self.assertTrue(self.rows(t)[0]["approximate"])

    def test_classes(self):
        t = "As of the date of this Annual Report, there are 2,345 Class A Ordinary Shares and 3,456 Class B Ordinary Shares outstanding"
        (a,) = self.rows(t + " " + t)
        self.assertIsNone(a["day"])
        self.assertEqual(a["counts"], {"class_A": 2345, "class_B": 3456})

    def test_warrant(self):
        t = "There are currently 10,000 Series B Warrants outstanding. The 30,000 shares included in this prospectus represent our estimate based on an assumed adjusted exercise price of $1.00"
        (x,) = terms(t)
        self.assertEqual(
            (x["warrants"], x["estimated_underlying"], x["assumed_usd"]),
            (10000, 30000, "1.00"),
        )

    def test_split(self):
        t = "Reverse Stock Split will reduce the number of outstanding Class A Ordinary Shares of the Company from 500,000 to approximately 5,000 Class A Ordinary Shares"
        self.assertEqual(self.rows(t)[0]["rule"], "planned_split")

    def test_index(self):
        t = 'EDGAR Filing Documents for 1-2 <div>Documents</div><div class="info">2</div><td scope="row"><a href="/12/a.htm">'
        x = audit(
            b"1-2 PUBLIC DOCUMENT COUNT: 2\n<DOCUMENT>\n<FILENAME>a.htm\n", t, "1-2"
        )
        self.assertTrue(x["quarantine"])
        self.assertFalse(x["missing_links"])
        with self.assertRaises(ValueError):
            audit(b"", t, "2-3")


class TestOffering(unittest.TestCase):
    def test_conditions(self):
        t = "Up to 1,000 Units, comprising Up to 1,000 Class A Ordinary Shares which shall be offered together with underlying Common Warrants which are exercisable into 2,000 Class A Ordinary Shares. This is based upon 3,000 Class A Ordinary Shares and 1,000 Class B Ordinary Shares issued and outstanding as of the date of this prospectus. 4,000 Class A Ordinary Shares and 1,000 Class B Ordinary Shares, excluding the 2,000 Class A Ordinary Shares underlying the Common Warrants. 6,000 Class A Ordinary Shares and 1,000 Class B Ordinary Shares, including the 2,000 Class A Ordinary Shares underlying the Common Warrants."
        self.assertEqual(next(terms(t))["if_sold_exercised_A"], 6000)
        self.assertFalse(list(terms(t.replace("including", "excluding"))))
