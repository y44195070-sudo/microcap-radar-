"""Offline, dated SEC registration evidence. No current liquidity inference."""

import json
import re
import sys
from datetime import datetime
from pathlib import Path

from contracts import timestamp
from filing_text import effect_fields, split_submission
from sources import document
from supply import supply_state
from transport import Store, check, encode, now, sha

NUM = r"([1-9]\d{0,2}(?:,\d{3})+|[1-9]\d*)"
CLASS = r"((?:Class [A-Z] )?Ordinary Shares|Shares of Common Stock)"


def count(x):
    return int(x.replace(",", ""))


def cover(text, number, filed):
    head = text[:2200]
    numbers = set(re.findall(r"\b333-\d+\b", head[:550]))
    if numbers != {number}:
        return {"review": "ambiguous_or_missing_number"}
    out = {
        "supplement": bool(
            re.search(r"prospectus supplement", head[:350], re.IGNORECASE)
        )
    }
    stop = re.search(
        r"Effective ([A-Za-z]+ \d{1,2}, \d{4}), the Company and the Selling Shareholder mutually agreed to suspend use of the Prospectus",
        head,
        re.IGNORECASE,
    )
    if stop and "USE OF THE PROSPECTUS IS SUSPENDED." in head:
        day = datetime.strptime(stop[1], "%B %d, %Y").date().isoformat()
        check(day <= filed, "future stop")
        out.update(suspended_from=day, stop_offset=stop.start())
    m = re.search(
        r"\b"
        + NUM
        + " "
        + CLASS
        + r" (?:(?:offered by the Selling Shareholders )?This prospectus\b)",
        head[:650],
        re.IGNORECASE,
    )
    if not m:
        return out
    out.update(shares=count(m[1]), security=m[2].lower(), offset=m.start())
    if out["supplement"]:
        return out
    if (
        re.search(
            r"As of the date of this prospectus, we have not issued any of our Class A ordinary shares to [^.]{1,120} under the Purchase Agreement\.",
            head,
            re.IGNORECASE,
        )
        and "may be issued by us" in head
        and out["security"] == "class a ordinary shares"
    ):
        out["issued_at_cover"] = 0
    held = [
        count(n)
        for n in re.findall(
            r"\([ivx]+\) " + NUM + r" of which are held by ", head, re.IGNORECASE
        )
    ]
    if held and sum(held) == out["shares"] and "relates to the resale" in head:
        out.update(held_components=held, issued_at_cover=sum(held))
    return out


def summarize(rows):
    regs = [r for r in rows if r["form"] in ("S-1", "F-1", "S-3", "F-3")]
    effects = [r for r in rows if "notice" in r]
    pros = [r for r in rows if r["form"].startswith("424")]
    covers = [r for r in pros if "shares" in r]
    values = {(r["shares"], r["security"]) for r in covers}
    stops = [r for r in pros if "suspended_from" in r]
    matched = any(
        e["notice"]["form"] == r["form"] and r["filed"] <= e["notice"]["effective_date"]
        for e in effects
        for r in regs
    )
    base = [r for r in covers if not r["supplement"]]
    state = "review"
    if stops:
        state = "suspension_reported_check_resumption"
    elif len(values) > 1:
        state = "changed_cover_review_units"
    elif matched and pros:
        state = "effect_and_prospectus_seen"
    return {
        "state": state,
        "registration_seen": bool(regs),
        "matched_effect": matched,
        "prospectuses": len(pros),
        "repeated_covers": len(covers) - len(values),
        "single_cover_shares": base[0]["shares"]
        if len(base) == 1 and len(values) == 1 and len(covers) == len(pros)
        else None,
        "saleable_now": None,
        "rows": rows,
    }


def lock_status(lot, party, checkpoint, cutoff, events):
    """Use only explicit, adjudicated restriction changes for this exact scope."""
    cut = timestamp(cutoff)
    check(cut <= timestamp(now()) and lot and party, "scope")
    changes = {}
    for e in events:
        if (e["lot"], e["party"]) != (lot, party):
            continue
        when = timestamp(e["effective"])
        if when > cut or timestamp(e["known"]) > cut:
            continue
        check(e["source"] and type(e["released"]) is bool, "evidence")
        check(
            when not in changes or changes[when]["released"] == e["released"],
            "conflict",
        )
        changes[when] = e
    latest = changes[max(changes)] if changes else None
    return {
        "checkpoint": checkpoint,
        "last_change": latest,
        "released": latest["released"] if latest else None,
    }


def reviewed_lots(routes, cutoff):
    """Only pre-adjudicated disjoint lots on one security basis, one snapshot."""
    seen = {}
    basis = None
    cut = timestamp(cutoff)
    check(cut <= timestamp(now()), "future")
    for r in routes:
        check(r["basis"] and (basis is None or basis == r["basis"]), "basis")
        basis = r["basis"]
        check(
            r["lot"]
            and r["route"]
            and r["source"]
            and timestamp(r["known"]) <= cut
            and timestamp(r["asof"]) == cut,
            "snapshot",
        )
        n = r["remaining"]
        check(n is None or type(n) is int and n >= 0, "remaining")
        item = seen.setdefault(r["lot"], {"quantity": n, "paths": {}})
        check(
            item["quantity"] == n and r["route"] not in item["paths"], "conflicting lot"
        )
        flags = {
            k: r[k]
            for k in (
                "registered",
                "effective",
                "issued",
                "transferable",
                "unrestricted",
            )
        }
        check(
            type(r["prospectus_usable"]) is bool or r["prospectus_usable"] is None,
            "usability",
        )
        status = supply_state(**flags)
        if r["prospectus_usable"] is False:
            status = "blocked_on_reviewed_route"
        elif r["prospectus_usable"] is None and status == "reviewed_route_only":
            status = "unknown"
        item["paths"][r["route"]] = status
        item.setdefault("evidence", {})[r["route"]] = dict(r)
    confirmed = [
        v["quantity"]
        for v in seen.values()
        if "reviewed_route_only" in v["paths"].values() and v["quantity"] is not None
    ]
    return {
        "lots": seen,
        "reviewed_subset": sum(confirmed) if confirmed else None,
        "total_market_supply": None,
    }


def run(paths, pin, roots):
    blobs = [Path(x).read_bytes() for x in paths]
    check(sha(encode([sha(b) for b in blobs])) == pin, "input")
    data, chains, old = map(json.loads, blobs)
    cut = timestamp(data["cutoff"])
    check(
        old["pin"] == sha(blobs[0])
        and old["cutoff"] == data["cutoff"]
        and cut <= timestamp(now()),
        "snapshot",
    )
    stores = [Store(Path(x)) for x in roots]
    idx = {}
    for key, rows in chains.items():
        for r in rows:
            check(r["acc"] not in idx, "ambiguous accession")
            idx[r["acc"]] = (key, r)
    out = {}
    for sym, issuer in data["issuers"].items():
        groups = {}
        out[sym] = {
            "routes": {},
            "checkpoints": [],
            "unlinked": [],
            "eligible": False,
            "saleable_now": None,
        }
        for acc, x in issuer["documents"].items():
            if "quarantine" in x:
                continue
            src = x["source"]
            check(timestamp(x["accepted"]) <= timestamp(src["received"]) <= cut, "time")
            prev = old["issuers"][sym]["documents"][acc]
            check(prev["source"] == src, "checkpoint source")
            for p in prev["conditional_dates"]:
                out[sym]["checkpoints"].append(dict(**p, acc=acc, source=src))
            if not x["form"].startswith(("424", "EFFECT", "S-1", "F-1", "S-3", "F-3")):
                continue
            if acc not in idx:
                out[sym]["unlinked"].append(acc)
                continue
            key, r = idx[acc]
            cik, num = key.split("/")
            check(
                num == r["number"]
                and all(x[k] == r[k] for k in ("form", "filed", "accepted")),
                "index",
            )
            name, url = document(cik, acc)
            st = next(
                s for s in stores if (s.root / "records" / (name + ".json")).exists()
            )
            raw = st.request(name, url)
            check(st.used[name] == src, "source")
            row = dict(
                acc=acc, source=src, **{k: x[k] for k in ("form", "filed", "accepted")}
            )
            if x["form"].startswith(("424", "EFFECT")):
                _part, body, t = next(
                    z
                    for z in split_submission(
                        raw, cik, acc, x["form"], r["primary"] or ""
                    )
                    if z[0]["main"]
                )
                if x["form"] == "EFFECT":
                    row["notice"] = effect_fields(body, cik, num)
                    check(
                        row["notice"]["effective_date"] <= data["asof"], "future effect"
                    )
                else:
                    row.update(cover(t, num, x["filed"]))
            groups.setdefault(key, []).append(row)
        out[sym]["routes"] = {
            k: summarize(sorted(v, key=lambda x: x["accepted"]))
            for k, v in groups.items()
        }
    return {"pin": pin, "asof": data["asof"], "cutoff": data["cutoff"], "issuers": out}


if __name__ == "__main__":
    result = run(sys.argv[1:4], sys.argv[4], sys.argv[6:])
    with open(sys.argv[5], "xb") as f:
        f.write(encode(result))
