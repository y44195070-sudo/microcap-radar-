import unittest

from resale import cover, lock_status, reviewed_lots, summarize

T = "2025-01-01T00:00:00Z"
U = "2025-02-01T00:00:00Z"
V = "2025-03-01T00:00:00Z"
R = {
    "lot": "L",
    "basis": "issuer/common/B",
    "source": "fixture",
    "route": "a",
    "known": T,
    "asof": U,
    "remaining": 11,
    "registered": True,
    "effective": True,
    "issued": True,
    "transferable": True,
    "unrestricted": True,
    "prospectus_usable": True,
}
E = {
    "lot": "L",
    "party": "holder",
    "known": T,
    "effective": T,
    "released": True,
    "source": "fixture",
}


def lock(*events):
    return lock_status("L", "holder", "2024-10-01", U, events)["released"]


def parse(text):
    return cover("Registration No. 333-123 " + text, "333-123", "2025-01-01")


class TestResale(unittest.TestCase):
    def test_duplicate(self):
        self.assertEqual(
            reviewed_lots([R, R | {"route": "b"}], U)["reviewed_subset"], 11
        )

    def test_distinct(self):
        self.assertEqual(reviewed_lots([R, R | {"lot": "B"}], U)["reviewed_subset"], 22)

    def test_invalid(self):
        for delta in (
            {"route": "b", "remaining": 10},
            {"known": V},
            {"asof": T},
            {"basis": "other"},
            {"issued": 1},
            {"remaining": -1},
            {},
            {"source": ""},
        ):
            with self.assertRaises(ValueError):
                reviewed_lots([R, R | delta], U)

    def test_missing(self):
        for k in (
            "registered",
            "effective",
            "issued",
            "transferable",
            "unrestricted",
            "prospectus_usable",
            "remaining",
        ):
            self.assertIsNone(reviewed_lots([R | {k: None}], U)["reviewed_subset"])

    def test_stop(self):
        self.assertEqual(
            reviewed_lots([R | {"prospectus_usable": False}], U)["lots"]["L"]["paths"][
                "a"
            ],
            "blocked_on_reviewed_route",
        )

    def test_no_auto_unlock(self):
        self.assertIsNone(
            lock(
                E | {"party": "issuer"},
                E | {"lot": "X"},
                E | {"known": V},
                E | {"effective": V},
            )
        )

    def test_relock(self):
        self.assertTrue(lock(E))
        self.assertFalse(lock(E | {"effective": U, "released": False}, E))
        with self.assertRaises(ValueError):
            lock(E, E | {"released": False})

    def test_ambiguous(self):
        self.assertIn("review", parse("333-444 1,000 Ordinary Shares This prospectus"))

    def test_unbalanced(self):
        self.assertNotIn(
            "issued_at_cover",
            parse(
                "100 Ordinary Shares This prospectus relates to the resale (i) 90 of which are held by X"
            ),
        )

    def test_changed(self):
        a = {"form": "424B3", "shares": 10, "security": "a", "supplement": False}
        self.assertIsNone(
            summarize([a, a | {"shares": 1, "supplement": True}])["single_cover_shares"]
        )
        self.assertEqual(
            summarize([a, a | {"supplement": True}])["single_cover_shares"], 10
        )

    def test_effect_only(self):
        self.assertIsNone(summarize([{"form": "EFFECT", "notice": {}}])["saleable_now"])

    def test_future_stop(self):
        with self.assertRaises(ValueError):
            parse(
                "Effective July 2, 2025, the Company and the Selling Shareholder mutually agreed to suspend use of the Prospectus. USE OF THE PROSPECTUS IS SUSPENDED."
            )
