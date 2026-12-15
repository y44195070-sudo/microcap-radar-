"""Collect or replay a distinct ownership sample for any symbols in a SEC directory."""

import argparse
import json
from pathlib import Path
from xml.etree.ElementTree import ParseError

from contracts import timestamp
from ingest import filings
from ownership import KINDS, day, submission
from rights import rights
from sources import SEC, document, initial, prefetch
from transport import Store, check, encode, now, sha


def select(directory, symbols):
    result = {}
    for cik, name, symbol, venue in directory["data"]:
        if symbol in symbols:
            check(symbol not in result, "duplicate ticker")
            result[symbol] = str(cik).zfill(10)
    check(
        len(set(result.values())) == len(symbols) > 0, "unresolved or duplicate symbol"
    )
    return result


def latest(rows, start, end):
    check(day(start) == start and day(end) == end and start <= end, "date range")
    chosen = {}
    for r in sorted(rows.values(), key=lambda r: (timestamp(r[4]), r[1]), reverse=True):
        family = r[2].removesuffix("/A")
        if family in KINDS and start <= r[3] <= end:
            chosen.setdefault(family, r)
    return list(chosen.values())


def capture(directory, store, symbols, start, end):
    ids = select(json.loads(directory.request(*next(initial([])))), symbols)
    batch = {}
    for sym, c in ids.items():
        key = "sub_" + c
        src = (
            directory
            if (directory.root / "records" / (key + ".json")).exists()
            else store
        )
        data = json.loads(src.request(key, SEC + "/submissions/CIK" + c + ".json"))
        check(
            str(data["cik"]).zfill(10) == c and sym in data["tickers"],
            "submissions identity",
        )
        recent = data["filings"]["recent"]
        rows = latest(filings(recent, c, key, src.used[key]["received"]), start, end)
        batch[sym] = {
            "cik": c,
            "oldest_recent": min(recent["filingDate"], default=None),
            "selected": rows,
        }
    requests = [document(r[0], r[1]) for x in batch.values() for r in x["selected"]]
    if store.live:
        prefetch(store, requests)
    for pair in requests:
        store.request(*pair)
    return {
        "batch": batch,
        "start": start,
        "end": end,
        "sources": {**directory.used, **store.used},
    }


def review(desc, store, pin, cutoff):
    check(sha(encode(desc)) == pin, "pin")
    stop = timestamp(cutoff)
    check(
        stop <= timestamp(now())
        and all(timestamp(m["received"]) <= stop for m in desc["sources"].values()),
        "cutoff",
    )
    out = {}
    for sym, group in desc["batch"].items():
        docs = {}
        out[sym] = {
            "cik": group["cik"],
            "documents": docs,
            "float": None,
            "automatic_deduction": None,
            "eligible": False,
        }
        for c, a, f, d, t, primary, _, _, _ in group["selected"]:
            key, url = document(c, a)
            raw = store.request(key, url)
            check(
                store.used[key] == desc["sources"][key]
                and timestamp(t) <= timestamp(store.used[key]["received"]),
                "observation",
            )
            try:
                row = submission(raw, c, a, f, d, primary)
                if f.startswith("SCHEDULE") and row["status"] == "review":
                    part = row["part"]
                    row["rights"] = rights(
                        raw[part["offset"] : part["offset"] + part["size"]]
                    )
            except (ValueError, ParseError) as e:
                row = {"status": "quarantine", "error": str(e)}
            docs[a] = {"form": f, "filed": d, "accepted": t, "source": key, **row}
    return {"pin": pin, "cutoff": cutoff, "issuers": out}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for k in ("directory", "store", "out"):
        p.add_argument("--" + k, type=Path, required=True)
    for k in ("start", "end", "symbols"):
        p.add_argument("--" + k, required=True)
    p.add_argument("--collect", action="store_true")
    p.add_argument("--pin")
    p.add_argument("--cutoff")
    a = p.parse_args()
    check(not a.out.exists(), "output exists")
    st = Store(a.store, a.collect)
    desc = capture(Store(a.directory), st, a.symbols.split(","), a.start, a.end)
    pin = sha(encode(desc))
    if a.collect:
        blob = encode(desc)
        print(pin, max(m["received"] for m in desc["sources"].values()))
    else:
        blob = encode(review(desc, st, a.pin, a.cutoff))
    with a.out.open("xb") as stream:
        stream.write(blob)
