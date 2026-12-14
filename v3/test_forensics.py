import unittest

from cover import parse_cover
from filing_text import effect_fields, split_submission, visible
from forensics import evidence, facts, stage, validate


class Tests(unittest.TestCase):
    def test_hidden(self):
        self.assertEqual(
            visible(
                b"<p>ab<span>c</span></p><ix:hidden>500</ix:hidden><script>hack</script>d"
            ),
            "abc d",
        )

    def test_bad_html(self):
        with self.assertRaises(ValueError):
            visible(b"<script>hack")

    def test_draft(self):
        self.assertIsNone(stage("F-1", "377-1"))
        self.assertIsNone(stage("8-K", "333-111"))
        self.assertIsNone(stage("EFFECT", "333-1,333-2"))

    def test_steps(self):
        self.assertEqual(
            [stage(f, "333-12") for f in ("S-1", "S-1/A", "EFFECT", "424B3", "RW")],
            ["registration", "amendment", "notice", "prospectus", "withdrawal_request"],
        )

    def test_hold(self):
        self.assertIn(
            "prospectus_hold",
            [x["candidate"] for x in evidence("Use of the prospectus is suspended.")],
        )

    def test_pending(self):
        events = evidence(
            "Regained compliance with the minimum bid price requirement. Remain stayed pending the Panel’s written decision."
        )
        self.assertCountEqual(
            [e["candidate"] for e in events],
            ["listing", "bid_recovered", "panel_pending"],
        )

    def test_identity(self):
        b = b"<SEC-DOCUMENT>\nACCESSION NUMBER: a\nCENTRAL INDEX KEY: c\nPUBLIC DOCUMENT COUNT: 1\n<DOCUMENT>\n<TYPE>F-1\n<SEQUENCE>1\n<FILENAME>form.htm\n<TEXT>abc</TEXT>\n</DOCUMENT>\n</SEC-DOCUMENT>"
        part, body, _t = next(split_submission(b, "c", "a", "F-1", "fee.htm"))
        self.assertTrue(part["name_conflict"])
        self.assertEqual(b[part["offset"] : part["offset"] + part["size"]], body)
        for raw in [b[:-10], b.replace(b"F-1", b"F-3")]:
            with self.assertRaises(ValueError):
                list(split_submission(raw, "c", "a", "F-1", ""))

    def test_effect(self):
        xml = b"<x><submissionType>EFFECT</submissionType><testOrLive>LIVE</testOrLive><cik>1</cik><fileNumber>333-1</fileNumber><form>S-1</form><finalEffectivenessDispDate>2020-01-01</finalEffectivenessDispDate><finalEffectivenessDispTime>12:00:00</finalEffectivenessDispTime></x>"
        self.assertEqual(effect_fields(xml, "0000000001", "333-1")["form"], "S-1")
        for raw in [
            xml.replace(b"LIVE", b"TEST"),
            xml.replace(b"333-1", b"333-2"),
            b"<!DOCTYPE x>" + xml,
        ]:
            with self.assertRaises(ValueError):
                effect_fields(raw, "0000000001", "333-1")

    def test_cut(self):
        with self.assertRaises(ValueError):
            validate(["2020-01-01T12:00:01Z"], "2020-01-01T12:00:00Z")

    def test_cover(self):
        x = "Up to 1,000 Ordinary Shares This prospectus relates to (i) 400 of which are held by X (ii) 600 of which are held by Y"
        self.assertTrue(parse_cover(x)["balances"])
        self.assertFalse(parse_cover(x.replace("400", "401"))["balances"])
        self.assertIsNone(parse_cover(x)["newly_issued"])
        self.assertIsNone(parse_cover("1,000 shares"))

    def fixture(self, unit="USD", acc="a", value=-100):
        d = {"accn": "a", "end": "2020-03-31", "filed": "2020-05-01", "val": 200}
        cf = dict(d, start="2020-01-01", val=value, accn=acc)
        return facts(
            {
                "us-gaap": {
                    "CashAndCashEquivalentsAtCarryingValue": {"units": {"USD": [d]}},
                    "NetCashProvidedByUsedInOperatingActivities": {
                        "units": {unit: [cf]}
                    },
                }
            },
            dict.fromkeys("ab", d),
            "2020-05-01",
        )["historical_months_estimate"]

    def test_burn(self):
        self.assertEqual(self.fixture(), 5.98)

    def test_no_burn(self):
        self.assertIsNone(self.fixture(value=4))

    def test_currency(self):
        self.assertIsNone(self.fixture("EUR"))

    def test_other_accession(self):
        self.assertIsNone(self.fixture(acc="b"))

    def test_os(self):
        d = {"accn": "a", "end": "2020-03-31", "filed": "2020-05-01", "val": 200}
        for items, day in [([d], "2020-04-01"), ([d, dict(d, val=500)], "2020-05-01")]:
            out = facts(
                {
                    "dei": {
                        "EntityCommonStockSharesOutstanding": {
                            "units": {"shares": items}
                        }
                    }
                },
                {"a": d},
                day,
            )
            self.assertIsNone(out["reported_os"])
            self.assertIsNone(out["actual_float"])
