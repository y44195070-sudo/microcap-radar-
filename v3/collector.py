"""Phase 2 acquisition. Never publishes or reads research/Outcome data."""

import argparse
import datetime as dt
import json
import os
import sqlite3
import uuid
from pathlib import Path

from contracts import timestamp
from ingest import body_check, daily, identities, issuer, short_data
from sources import document, facts, initial, market, prefetch, seeds
from transport import Store, atomic, check, encode, now, sha

FORMAT = "radar-v3-acquisition-1"
SCHEMA = """
CREATE TABLE IF NOT EXISTS runs(
 run TEXT PRIMARY KEY, started TEXT, finished TEXT, status TEXT, batch TEXT, detail TEXT);
CREATE TABLE IF NOT EXISTS batches(
 batch TEXT PRIMARY KEY, asof TEXT, session TEXT, summary TEXT, descriptor TEXT);
CREATE TABLE IF NOT EXISTS sources(
 batch TEXT, key TEXT, url TEXT, request TEXT, received TEXT, digest TEXT, bytes INTEGER,
 PRIMARY KEY(batch,key));
CREATE TABLE IF NOT EXISTS filings(
 batch TEXT,cik TEXT, accession TEXT, form TEXT, filed TEXT, accepted TEXT,
 primary_name TEXT, revision TEXT, source_key TEXT, row_no INTEGER,
 PRIMARY KEY(batch,cik,accession));
CREATE TABLE IF NOT EXISTS documents(
 batch TEXT,cik TEXT,accession TEXT,index_days TEXT,digest TEXT,parts INTEGER,
 PRIMARY KEY(batch,cik,accession));
CREATE TABLE IF NOT EXISTS signals(
 batch TEXT,cik TEXT,legacy TEXT,symbol TEXT,venue TEXT,settlement TEXT,
 short_position INTEGER,short_volume TEXT,threshold TEXT,os_tag INTEGER,
 PRIMARY KEY(batch,cik));
CREATE TABLE IF NOT EXISTS changes(
 batch TEXT,cik TEXT,accession TEXT,kind TEXT, PRIMARY KEY(batch,cik,accession));
CREATE TABLE IF NOT EXISTS current_batch(slot INTEGER PRIMARY KEY CHECK(slot=1),batch TEXT);
"""


def dates(asof, sessions):
    days = [dt.date.fromisoformat(x) for x in sessions]
    check(
        days == sorted(set(days))
        and len(days) == 5
        and all(x.weekday() < 5 for x in days),
        "five ordered sessions required",
    )
    check(0 <= (dt.date.fromisoformat(asof) - days[-1]).days <= 5, "stale sessions")
    return days


def acquire(store, asof, sessions):
    days = dates(asof, sessions)
    rows = seeds()
    requests = [*initial(days), *market(days[-1]), *[facts(r) for r in rows]]
    if store.live:
        prefetch(store, requests)
    count = identities(store, rows, dt.date.fromisoformat(asof))
    fs = {r["cik"]: issuer(store, r) for r in rows}
    total, hits = daily(store, days, fs)
    if store.live:
        prefetch(store, [document(c, a) for c, a in hits])
    docs = []
    for (c, a), seen in sorted(hits.items()):
        data = store.request(*document(c, a))
        docs.append(
            (c, a, ",".join(sorted(set(seen))), sha(data), body_check(data, c, a))
        )
    settle, si, vol, reg = short_data(store, days[-1])
    signals = []
    for r in rows:
        cik, sym, v = r["cik"], r["symbol"], r["venue"]
        data = json.loads(store.request(*facts(r)))
        check(
            str(data["cik"]).zfill(10) == cik
            and isinstance(data["facts"], dict)
            and data["facts"],
            "bad companyfacts",
        )
        tag = bool(
            data["facts"].get("dei", {}).get("EntityCommonStockSharesOutstanding")
        )
        signals.append(
            (
                cik,
                r["legacy"],
                sym,
                v,
                settle,
                si.get(sym),
                vol.get(sym),
                reg.get(sym, "NOT_LISTED") if v == "Nasdaq" else None,
                int(tag),
            )
        )
    files = sorted(x for group in fs.values() for x in group.values())
    for m in store.used.values():
        check(timestamp(m["received"]) <= timestamp(now()), "future capture")
    descriptor = {
        "version": FORMAT,
        "asof": asof,
        "sessions": sessions,
        "seed": rows,
        "sources": store.used,
    }
    summary = {
        "directory_rows": count,
        "issuers": len(rows),
        "listed": sum(r["venue"] != "OTC" for r in rows),
        "filings": len(files),
        "missing_primary": sum(x[5] is None for x in files),
        "history_files": sum(k.startswith("CIK") for k in store.used),
        "index_rows": total,
        "submissions": len(docs),
        "parts": sum(x[-1] for x in docs),
        "outside_window": sum(fs[c][a][3] not in sessions for c, a in hits),
        "companyfacts": len(signals),
        "os_tag_present": sum(x[-1] for x in signals),
        "si_settlement": settle,
        "si_rows": len(si),
        "volume_rows": len(vol),
        "threshold_rows": len(reg),
        "responses": len(store.used),
        "raw_bytes": sum(x["bytes"] for x in store.used.values()),
    }
    return descriptor, summary, files, docs, signals


def changes(old, new):
    old = {(x[0], x[1]): x[2] for x in old}
    new = {(x[0], x[1]): x[7] for x in new}
    check(old.keys() <= new.keys(), "history shrank; review missing accessions")
    return [
        (c, a, "FIRST_SEEN" if (c, a) not in old else "REVISED")
        for (c, a), rev in new.items()
        if old.get((c, a)) != rev
    ]


def content_id(desc):
    # Observation times belong to the run ledger, not the deduplication key.
    stable = {
        key: {k: v for k, v in m.items() if k != "received"}
        for key, m in desc["sources"].items()
    }
    return sha(encode({**desc, "sources": stable}))


def commit(db, result):
    desc, summary, files, docs, signals = result
    batch = content_id(desc)
    prior = db.execute("SELECT batch FROM current_batch").fetchone()
    if prior and prior[0] == batch:
        check(
            json.loads(
                db.execute(
                    "SELECT summary FROM batches WHERE batch=?", prior
                ).fetchone()[0]
            )
            == summary,
            "non-deterministic summary",
        )
        return batch, "UNCHANGED", summary, 0
    if prior:
        a, s, old_data = db.execute(
            "SELECT asof,session,descriptor FROM batches WHERE batch=?", prior
        ).fetchone()
        check(desc["asof"] >= a and desc["sessions"][-1] >= s, "older snapshot")
        old = json.loads(old_data)
        check(old["seed"] == desc["seed"], "seed change requires reconciliation")
        for key, m in desc["sources"].items():
            if key in old["sources"]:
                prev_m = old["sources"][key]
                newer = timestamp(m["received"]) > timestamp(prev_m["received"])
                check(newer or m == prev_m, "older or ambiguous source: " + key)
        old_summary = json.loads(
            db.execute("SELECT summary FROM batches WHERE batch=?", prior).fetchone()[0]
        )
        check(
            summary["si_settlement"] >= old_summary["si_settlement"], "older settlement"
        )
        prev = db.execute(
            "SELECT cik,accession,revision FROM filings WHERE batch=?", prior
        )
        delta = changes(prev, files)
    else:
        delta = []
    db.execute(
        "INSERT INTO batches VALUES(?,?,?,?,?)",
        (
            batch,
            desc["asof"],
            desc["sessions"][-1],
            encode(summary).decode(),
            encode(desc).decode(),
        ),
    )
    db.executemany(
        "INSERT INTO sources VALUES(?,?,?,?,?,?,?)",
        [
            (
                batch,
                k,
                m["url"],
                json.dumps(m["request"]),
                m["received"],
                m["sha256"],
                m["bytes"],
            )
            for k, m in desc["sources"].items()
        ],
    )
    for table, rows, n in [
        ("filings", files, 10),
        ("documents", docs, 6),
        ("signals", signals, 10),
        ("changes", delta, 4),
    ]:
        db.executemany(
            f"INSERT INTO {table} VALUES(" + ",".join("?" * n) + ")",
            [(batch, *r) for r in rows],
        )
    db.execute("INSERT OR REPLACE INTO current_batch VALUES(1,?)", (batch,))
    return batch, "UPDATED" if prior else "BASELINE", summary, len(delta)


def run(db, collect):
    db.executescript(SCHEMA)
    run_id = uuid.uuid4().hex
    start = now()
    try:
        db.execute("BEGIN IMMEDIATE")
        result = collect()
        batch, status, summary, n = commit(db, result)
        receipt = encode(
            {k: m["received"] for k, m in result[0]["sources"].items()}
        ).decode()
        db.execute(
            "INSERT INTO runs VALUES(?,?,?,?,?,?)",
            (run_id, start, now(), status, batch, receipt),
        )
        db.commit()
        return dict(batch=batch, status=status, changes=n, **summary)
    except Exception as exc:
        db.rollback()
        reason = type(exc).__name__ + " " + str(exc)[:450]
        with db:
            db.execute(
                "INSERT INTO runs VALUES(?,?,?,?,?,?)",
                (run_id, start, now(), "FAILED", None, reason),
            )
        raise


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--capture", required=True)
    p.add_argument("--asof", required=True)
    p.add_argument("--sessions", nargs=5, required=True)
    p.add_argument("--live", action="store_true")
    args = p.parse_args()
    os.umask(0o077)
    root = args.root.resolve()
    check(
        not root.is_relative_to(Path(__file__).resolve().parents[1]),
        "choose private storage outside repo",
    )
    check(
        args.capture.isascii() and args.capture.replace("-", "").isalnum(),
        "unsafe capture",
    )
    capture = root / "captures" / args.capture
    check(capture.resolve().is_relative_to(root), "capture path")
    root.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(root / "history.sqlite", timeout=5)
    try:

        def job():
            check(
                not (args.live and (capture / "manifest.json").exists()),
                "sealed capture: replay offline or choose a fresh capture name",
            )
            store = Store(capture, args.live)
            result = acquire(store, args.asof, args.sessions)
            seal = capture / "manifest.json"
            if seal.exists():
                check(
                    seal.read_bytes() == encode(result[0]), "capture manifest changed"
                )
            elif args.live:
                atomic(seal, encode(result[0]))
            else:
                raise ValueError("unsealed capture")
            return result

        print(json.dumps(run(db, job), sort_keys=True))
    finally:
        db.close()


if __name__ == "__main__":
    main()
