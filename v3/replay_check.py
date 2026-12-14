"""Destructive fault injection on disposable copies only. Never changes the input."""

import argparse
import json
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from transport import check, encode, sha


def replay(src):
    manifest = json.loads((src / "manifest.json").read_bytes())
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        cap = root / "captures" / "check"
        shutil.copytree(src, cap)
        cmd = [
            sys.executable,
            "-B",
            str(Path(__file__).with_name("collector.py")),
            "--root",
            str(root),
            "--capture",
            "check",
            "--asof",
            manifest["asof"],
            "--sessions",
            *manifest["sessions"],
        ]

        def invoke():
            p = subprocess.run(cmd, text=True, capture_output=True, check=False)
            check(p.returncode == 0, p.stderr[-300:])
            return json.loads(p.stdout)

        first = invoke()
        check(first["status"] == "BASELINE", "not a baseline")
        db = sqlite3.connect(root / "history.sqlite")

        def invariant():
            check(
                db.execute("pragma integrity_check").fetchone()[0] == "ok",
                "SQLite integrity",
            )
            check(
                db.execute("select batch from current_batch").fetchall()
                == [(first["batch"],)],
                "pointer moved",
            )
            check(
                db.execute("select count(*) from filings").fetchone()[0]
                == first["filings"],
                "duplicate filings",
            )
            check(
                db.execute("select count(*) from batches").fetchone()[0] == 1,
                "partial commit",
            )

        def reject(tag, key, mode, needle):
            rec = cap / "records" / (key + ".json")
            saved = rec.read_bytes()
            m = json.loads(saved)
            raw = cap / "raw" / m["sha256"]
            original = raw.read_bytes()
            try:
                if mode == "drop":
                    rec.unlink()
                elif mode == "flip":
                    raw.write_bytes(original[:-1] + bytes([original[-1] ^ 1]))
                elif mode == "short":
                    data = encode(json.loads(original)[:-1])
                    m.update(sha256=sha(data), bytes=len(data))
                    (cap / "raw" / m["sha256"]).write_bytes(data)
                    rec.write_bytes(encode(m))
                elif mode == "html":
                    data = b"<html><body>No data</body></html>"
                    m.update(sha256=sha(data), bytes=len(data))
                    (cap / "raw" / m["sha256"]).write_bytes(data)
                    rec.write_bytes(encode(m))
                p = subprocess.run(cmd, text=True, capture_output=True, check=False)
                check(
                    p.returncode != 0 and needle in p.stderr,
                    "unexpected fault result " + tag + " " + p.stderr[-200:],
                )
                check(
                    db.execute(
                        "select status from runs order by rowid desc limit 1"
                    ).fetchone()[0]
                    == "FAILED",
                    "no failure log",
                )
                invariant()
                print(tag, "BLOCKED")
            finally:
                rec.write_bytes(saved)
                raw.write_bytes(original)

        try:
            invariant()
            keys = list(manifest["sources"])
            reject(
                "history_page",
                next(k for k in keys if k.startswith("CIK")),
                "drop",
                "missing response",
            )
            reject(
                "index",
                next(k for k in keys if k.startswith("index_")),
                "drop",
                "missing response",
            )
            reject(
                "document_hash",
                next(k for k in keys if k.startswith("doc_")),
                "flip",
                "corrupt response",
            )
            reject("si_page", "si_5000", "drop", "missing response")
            reject("si_row", "si_0", "short", "SI page missing rows")
            reject("html_as_json", "ticker", "html", "JSONDecodeError")
            last = invoke()
            invariant()
            check(
                last["status"] == "UNCHANGED" and last["batch"] == first["batch"],
                "recovery failure",
            )
            print("RECOVERED", last["batch"], last["filings"])
        finally:
            db.close()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("capture", type=Path)
    replay(p.parse_args().capture)
