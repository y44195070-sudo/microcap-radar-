import unittest

from reset_review import extract, linked_review, reconcile


def hit(key, **kw):
    return {"rule": key, "part": 1, "values": kw}


def sample():
    issue = "January 1, 2025"
    return {
        "a": {
            "filed": "2025-02-05",
            "hits": [hit("pre_split_terms", issue=issue, price="1", shares="1,000")],
        },
        "b": {
            "filed": "2025-02-12",
            "hits": [
                hit("split_terms", issue=issue, ratio="10", day="February 3, 2025"),
                hit(
                    "combination_report",
                    price="5",
                    issued="10",
                    remaining="185",
                    end="February 10, 2025",
                ),
            ],
        },
    }


class TestReview(unittest.TestCase):
    def test_report_wins(self):
        (r,) = linked_review(sample())
        self.assertEqual(
            (
                r["reported_approx"],
                r["scenario_remaining"],
                r["scenario_minus_reported"],
            ),
            (185, "190", "5"),
        )
        self.assertIsNone(r["current_remaining"])

    def test_conflict(self):
        d = sample()
        d["c"] = d["a"]
        self.assertEqual(linked_review(d), [])

    def test_different_issue(self):
        d = sample()
        d["a"]["hits"][0]["values"]["issue"] = "January 2, 2025"
        self.assertEqual(linked_review(d), [])

    def test_future(self):
        d = sample()
        d["b"]["filed"] = "2025-02-09"
        self.assertEqual(linked_review(d), [])

    def test_missing(self):
        d = sample()
        d["b"]["hits"].pop(0)
        self.assertEqual(linked_review(d), [])

    def test_exhibit(self):
        d = sample()
        d["a"]["hits"][0]["part"] = 3
        self.assertEqual(linked_review(d), [])

    def test_bad_inputs(self):
        for args in (
            (1, 1, 0, 1),
            (2, 3, 1, 1),
            (2, 1, 20, 1),
            (2, 1, 0, -1),
            (2, 0, 1, 1),
        ):
            with self.assertRaises(ValueError):
                reconcile({"price": 1, "shares": 10}, *args)

    def test_definition(self):
        self.assertEqual(
            [
                x["rule"]
                for x in extract(
                    "full ratchet” or “weighted average” anti-dilution provisions"
                )
            ],
            ["definition_only"],
        )

    def test_voting(self):
        self.assertEqual(
            [
                x["rule"]
                for x in extract(
                    "dilutive issuances of Class A Ordinary Shares involving 20%"
                )
            ],
            ["voting_threshold"],
        )

    def test_conditional(self):
        self.assertFalse(
            list(
                extract(
                    "If the conversion price is adjusted to $0.01 per share pursuant to reset provisions"
                )
            )
        )

    def test_report(self):
        (h,) = extract(
            "On January 1, 2025, the conversion price was adjusted to $2.76 per share pursuant to the reset provisions"
        )
        self.assertEqual(h["values"]["price"], "2.76")

    def test_scope(self):
        self.assertEqual(
            [h["rule"] for h in extract("shall not apply to an Exempt Issuance")],
            ["exclusion"],
        )
