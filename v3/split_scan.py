"""Offline candidate review. Requires pinned capital and resale snapshots."""

import itertools
import json
import re
import sys
from datetime import datetime
from pathlib import Path

from contracts import timestamp
from dilution import compare
from filing_text import split_submission
from sources import document
from transport import Store, check, encode, now, sha
from warrant_lab import scan

SPLIT = re.compile(
    r"to effectuate a 1-for-([1-9]\d*) reverse stock split .{0,130}?Effective ([A-Za-z]+ \d{1,2}, \d{4}) at .{1,55}?every (\d+) shares .{1,230}?automatically combined and converted .{0,65}?into one",
    re.IGNORECASE,
)
CASH = re.compile(
    r"On ([A-Za-z]+ \d{1,2}, \d{4}), following (?:the )?receipt of stockholder approval, all ([\d,]+) of the pre-funded warrants were exercised (?:on|through) a cashless exercise,? into ([\d,]+) shares",
    re.IGNORECASE,
)
ITEM = re.compile(
    r"\(([ivx]+)\) (?:up to )?([\d,]+) shares of (?:our )?common stock", re.IGNORECASE
)


def day(x):
    return datetime.strptime(x, "%B %d, %Y").date().isoformat()


def extract(t, filed):
    hits = []
    for m in SPLIT.finditer(t):
        if m[1] == m[3] and int(m[1]) > 1 and day(m[2]) <= filed:
            hits.append(
                {
                    "type": "split",
                    "old_per_new": int(m[1]),
                    "day": day(m[2]),
                    "offset": m.start(),
                }
            )
    for m in CASH.finditer(t):
        used, issued = [int(x.replace(",", "")) for x in (m[2], m[3])]
        if 0 < issued <= used and day(m[1]) <= filed:
            hits.append(
                {
                    "type": "full_cashless",
                    "day": day(m[1]),
                    "offset": m.start(),
                    "used": used,
                    "shares_issued": issued,
                    "remaining_at_event": 0,
                }
            )
    for h in scan(t):
        if h["rule"] in ("issuance_reset", "quantity_link", "combination_window"):
            hits.append(dict(type="clause_review", **h))
    return hits


def parts(t, total):
    pairs = ITEM.findall(t[:2800])
    q = [int(n.replace(",", "")) for _, n in pairs]
    if (
        len(q) >= 2
        and [k for k, _ in pairs]
        == ["i", "ii", "iii", "iv", "v", "vi", "vii", "viii", "ix", "x"][: len(q)]
        and sum(q) == total
    ):
        return q


def reconcile(rows):
    result = []
    for a, b in itertools.pairwise(rows):
        if a["shares"] == b["shares"] and a["components"] == b["components"]:
            continue
        events = {
            (e["day"], e["old_per_new"])
            for e in b["hits"]
            if e["type"] == "split" and a["filed"] < e["day"] <= b["filed"]
        }
        r = {"previous": a["acc"], "next": b["acc"], "status": "review"}
        if (
            len(events) == 1
            and a["components"]
            and b["components"]
            and len(a["components"]) == len(b["components"])
            and a["security"] == b["security"] == "shares of common stock"
        ):
            d, n = events.pop()
            r.update(day=d, **compare(a["components"], b["components"], n))
            if r["matches_component_floor"]:
                r["status"] = "arithmetic_match_only"
        result.append(r)
    return result


def run(paths, pin, roots):
    raw = [Path(p).read_bytes() for p in paths]
    check(sha(encode([sha(b) for b in raw])) == pin, "pin")
    cap, prior = map(json.loads, raw)
    cut = timestamp(cap["cutoff"])
    check(
        cut <= timestamp(now())
        and cap["cutoff"] == prior["cutoff"]
        and cap["asof"] == prior["asof"],
        "cutoff",
    )
    stores = [Store(Path(p)) for p in roots]
    out = {}
    for sym, issuer in cap["issuers"].items():
        routes = prior["issuers"][sym]["routes"]
        docs = {}
        count = 0
        for acc, x in issuer["documents"].items():
            if "quarantine" in x:
                continue
            src = x["source"]
            cik = src["url"].split("/data/")[1].split("/")[0].zfill(10)
            name, url = document(cik, acc)
            st = next(
                s for s in stores if (s.root / "records" / (name + ".json")).exists()
            )
            blob = st.request(name, url)
            check(
                st.used[name] == src
                and timestamp(x["accepted"]) <= timestamp(src["received"]) <= cut,
                "source",
            )
            count += 1
            hits = []
            main = ""
            for part, _, t in split_submission(blob, cik, acc, x["form"], ""):
                if not t:
                    continue
                if part["main"]:
                    main = t
                hits.extend(
                    dict(h, part=part["sequence"], text_hash=sha(t.encode()))
                    for h in extract(t, x["filed"])
                )
            docs[acc] = {
                "acc": acc,
                "source": src,
                "filed": x["filed"],
                "hits": hits,
                "restated_hint": "retroactively adjusted to reflect the reverse stock splits"
                in main.lower(),
            }
            if x["form"].startswith("424"):
                docs[acc]["text"] = main[:2800]
        checks = {}
        for k, v in routes.items():
            rows = []
            for row in v["rows"]:
                if not row["form"].startswith("424"):
                    continue
                d = docs[row["acc"]]
                check(d["source"] == row["source"], "join")
                rows.append(
                    dict(
                        d,
                        shares=row.get("shares"),
                        security=row.get("security"),
                        components=parts(d["text"], row.get("shares")),
                    )
                )
            if v["state"] == "changed_cover_review_units":
                checks[k] = {
                    "transitions": reconcile(rows),
                    "covers": [
                        {j: r[j] for j in ("acc", "shares", "components")} for r in rows
                    ],
                }
        for d in docs.values():
            d.pop("text", None)
        out[sym] = {
            "scanned": count,
            "evidence": {
                a: d
                for a, d in docs.items()
                if d["hits"]
                or d["restated_hint"]
                or any(a == r["acc"] for c in checks.values() for r in c["covers"])
            },
            "checks": checks,
            "current_dilution": None,
            "eligible": False,
        }
    return {"asof": cap["asof"], "cutoff": cap["cutoff"], "pin": pin, "issuers": out}


if __name__ == "__main__":
    result = run(sys.argv[1:3], sys.argv[3], sys.argv[5:])
    with open(sys.argv[4], "xb") as f:
        f.write(encode(result))
