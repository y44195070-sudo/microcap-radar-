import unittest

from holder_review import latest, select
from ownership import bounds, parse, qty
from rights import rights


class OwnershipTests(unittest.TestCase):
    def test_qty(self):
        self.assertEqual(qty("2,001.25"), "2001.25")
        for n in ("-", None, "one", "1,0", "1e3", "NaN"):
            self.assertIsNone(qty(n))

    def test_identity(self):
        b = b"<ownershipDocument><documentType>4</documentType><periodOfReport>2026-04-01</periodOfReport><issuer><issuerCik>1</issuerCik></issuer><reportingOwner><reportingOwnerId><rptOwnerName>X</rptOwnerName><rptOwnerCik>2</rptOwnerCik></reportingOwnerId></reportingOwner></ownershipDocument>"
        self.assertEqual(parse(b, "0000000001", "4", "2026-04-02")["status"], "review")
        self.assertEqual(
            parse(b, "0000000002", "4", "2026-04-02")["status"], "different_issuer"
        )
        with self.assertRaises(ValueError):
            parse(b, "0000000001", "4", "2026-03-02")
        with self.assertRaises(ValueError):
            parse(b, "0000000001", "3", "2026-04-02")

    def test_unsafe(self):
        with self.assertRaises(ValueError):
            parse(b"<!DOCTYPE x><x/>", "1", "3", "2026-03-01")

    def test_shares(self):
        b = dict(
            lot="L",
            basis="issuer-A-2026",
            asof="2026-03-01",
            source="filing",
            disjoint=True,
            state="restricted",
            shares=40,
        )

        def calc(rows):
            return bounds(100, rows, basis=b["basis"], asof=b["asof"])

        self.assertEqual(calc([b, b]), {"lower": 0, "upper": 60, "point": None})
        for bad in (
            dict(b, basis="B"),
            dict(b, disjoint=False),
            dict(b, shares=41),
            dict(b, state="unknown"),
            dict(b, asof="2026-02-28"),
        ):
            with self.assertRaises(ValueError):
                calc([b, bad])

    def test_no_auto_point(self):
        self.assertIsNone(bounds(42, [], basis="x", asof="2026-02-01")["point"])

    def test_symbol(self):
        with self.assertRaises(ValueError):
            select({"data": [[1, "name", "X", "Y"], [2, "other", "X", "N"]]}, ["X"])

    def test_latest(self):
        rows = [
            ("1", str(i), f, "2026-03-01", f"2026-03-01T00:00:0{i}Z")
            for i, f in enumerate(["3", "4", "4/A"])
        ]
        self.assertEqual(
            [r[2] for r in latest(dict(enumerate(rows)), "2026-01-01", "2026-03-01")],
            ["4/A", "3"],
        )

    def test_rights(self):
        self.assertIn("warrant", rights(b"<x>Warrants</x>")["flags"])
        self.assertIsNone(
            rights(b"right to acquire 100 shares")["filing_date_candidate"]
        )


class ItemFour(unittest.TestCase):
    def test_zero(self):
        entry = "<coverPageHeaderReportingPersonDetails><reportingPersonName>X</reportingPersonName></coverPageHeaderReportingPersonDetails>"
        for n, expected in [(1, "0"), (2, None)]:
            b = f"<x><headerData><submissionType>SCHEDULE 13G/A</submissionType></headerData><formData><coverPageHeader><securitiesClassTitle>A</securitiesClassTitle><eventDateRequiresFilingThisStatement>01/01/2025</eventDateRequiresFilingThisStatement><issuerInfo><issuerCik>1</issuerCik></issuerInfo></coverPageHeader>{entry * n}<items><item4><amountBeneficiallyOwned>0</amountBeneficiallyOwned></item4></items></formData></x>"
            self.assertEqual(
                parse(b.encode(), "0000000001", "SCHEDULE 13G/A", "2025-01-02")[
                    "people"
                ][0]["aggregate"],
                expected,
            )
