"""Synthetic and network-free."""

import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from collector import dates, run
from ingest import body_check, filings
from sources import document
from transport import Store

C = "0000000012"
A = "0000000012-26-123456"
B = "0000000012-26-123457"
T = "2026-12-11T22:00:00Z"
U = "2026-12-11T23:00:00Z"
URL = "https://data.sec.gov/example"
PAGE = {
    "accessionNumber": [A],
    "form": ["6-K"],
    "primaryDocument": ["a.htm"],
    "filingDate": ["2026-12-11"],
    "acceptanceDateTime": [T],
}
BODY = (
    f"<SEC-DOCUMENT>\nACCESSION NUMBER: {A}\nCENTRAL INDEX KEY: {C}\nPUBLIC DOCUMENT COUNT: 1\n"
    "<DOCUMENT>abc</DOCUMENT></SEC-DOCUMENT>"
).encode()


def fixture(records=((A, "a"),), received=T):
    m = {
        "url": URL,
        "request": None,
        "sha256": str(records),
        "received": received,
        "bytes": 1,
    }
    desc = {
        "asof": "2026-12-14",
        "sessions": ["2026-12-11"],
        "sources": {"s": m},
        "seed": [C],
    }
    rows = [
        (C, a, "6-K", "2026-12-11", T, "x", rev, "s", i)
        for i, (a, rev) in enumerate(records)
    ]
    return desc, {"si_settlement": "2026-11-30"}, rows, [], []


class History(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.base = run(self.db, fixture)
        self.assertEqual(self.base["status"], "BASELINE")

    def test_observation_time_alone_does_not_duplicate(self):
        r = run(self.db, lambda: fixture(received=U))
        self.assertEqual(r["status"], "UNCHANGED")
        self.assertEqual(
            self.db.execute("select count(*) from filings").fetchone()[0], 1
        )
        self.assertEqual(self.db.execute("select count(*) from runs").fetchone()[0], 2)

    def test_increment_and_revision(self):
        r = run(self.db, lambda: fixture(((A, "b"), (B, "c")), U))
        self.assertEqual(r["changes"], 2)
        self.assertEqual(
            self.db.execute(
                "select accession,kind from changes order by accession"
            ).fetchall(),
            [(A, "REVISED"), (B, "FIRST_SEEN")],
        )
        self.assertEqual(
            self.db.execute(
                "select revision from filings where batch=?", (self.base["batch"],)
            ).fetchone()[0],
            "a",
        )

    def test_shrinking_history(self):
        with self.assertRaises(ValueError):
            run(self.db, lambda: fixture(((B, "b"),), U))
        self.assertEqual(
            self.db.execute("select batch from current_batch").fetchone()[0],
            self.base["batch"],
        )

    def test_late_sql_failure_rolls_back(self):
        def broken():
            r = fixture(((A, "b"),), U)
            r[-1].append(("missing values",))
            return r

        with self.assertRaises(sqlite3.Error):
            run(self.db, broken)
        for table in ("batches", "filings", "sources"):
            self.assertEqual(
                self.db.execute("select count(*) from " + table).fetchone()[0], 1
            )
        self.assertEqual(
            self.db.execute(
                "select count(*) from runs where status='FAILED'"
            ).fetchone()[0],
            1,
        )

    def test_older_source(self):
        with self.assertRaises(ValueError):
            run(self.db, lambda: fixture(((A, "b"),), "2025-01-01T00:00:00Z"))

    def test_rollback_after_failed_fetch(self):
        with self.assertRaises(ValueError):
            run(self.db, lambda: (_ for _ in ()).throw(ValueError("missing page")))
        self.assertEqual(run(self.db, fixture)["batch"], self.base["batch"])


class Validation(unittest.TestCase):
    def test_blank_name_stays_missing(self):
        self.assertIsNone(filings(PAGE | {"primaryDocument": [""]}, C, "s", U)[A][5])

    def test_incomplete_columns(self):
        with self.assertRaises(ValueError):
            filings(PAGE | {"form": []}, C, "s", U)

    def test_future_acceptance(self):
        with self.assertRaises(ValueError):
            filings(PAGE | {"acceptanceDateTime": [U]}, C, "s", T)

    def test_duplicate(self):
        with self.assertRaises(ValueError):
            filings({k: v + v for k, v in PAGE.items()}, C, "s", U)

    def test_archive(self):
        self.assertEqual(body_check(BODY, C, A), 1)
        for bad in (BODY[:-5], BODY.replace(b"COUNT: 1", b"COUNT: 2"), b"<html/>"):
            with self.assertRaises(ValueError):
                body_check(bad, C, A)

    def test_mismatched_filing(self):
        with self.assertRaises(ValueError):
            body_check(BODY, C, B)

    def test_invalid_path(self):
        with self.assertRaises(ValueError):
            document(C, "../xxx")

    def test_session_order(self):
        with self.assertRaises(ValueError):
            dates("2026-12-14", ["2026-12-11"] * 5)


@patch.dict("os.environ", {"SEC_USER_AGENT": "OfflineTest"})
class LocalStore(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.root = Path(root.name)

    def test_http_failure_no_persistence(self):
        def deny(*_):
            raise HTTPError(URL, 403, "", {}, None)

        with self.assertRaisesRegex(ValueError, "403"):
            Store(self.root, True, deny).request("s", URL)
        self.assertFalse((self.root / "records/s.json").exists())

    def test_retry_429(self):
        events = [429, 200]

        def f(*_):
            n = events.pop(0)
            if n == 429:
                raise HTTPError(URL, n, "", {}, None)
            return b"OK", {}

        with patch("transport.time.sleep"):
            self.assertEqual(Store(self.root, True, f).request("s", URL), b"OK")

    def test_missing_offline(self):
        with self.assertRaises(ValueError):
            Store(self.root).request("s", URL)

    def test_digest_tamper(self):
        s = Store(self.root, True, lambda *_: (b"abc", {}))
        s.request("s", URL)
        next((self.root / "raw").iterdir()).write_bytes(b"xyz")
        with self.assertRaisesRegex(ValueError, "corrupt"):
            Store(self.root).request("s", URL)

    def test_invalid_host(self):
        with self.assertRaises(ValueError):
            Store(self.root).request("s", "https://example.org/")

    def test_cache_request_binding(self):
        Store(self.root, True, lambda *_: (b"abc", {})).request("s", URL)
        with self.assertRaises(ValueError):
            Store(self.root).request("s", URL, {"offset": 2})
