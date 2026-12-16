"""Narrow English SEC disclosure patterns and non-destructive revision history."""
from datetime import date, datetime
from pathlib import Path
import json
import re
import sys

from contracts import timestamp
from filing_text import split_submission
from sources import document
from transport import Store, check, sha

DIGEST = "d74011adb942d246c02f79ffdc7663caf7610ffbac619e214d6cfe2699a9baff"
DAY = r"([A-Z][a-z]+ \d{1,2}, 20\d\d)"
BID = "nasdaq.bid"
PATTERNS = [
    (BID, "panel_extension", rf"On {DAY}, (?:the Company publicly disclosed that the Company has received|the Company received) a letter from Nasdaq notifying the Company that the Panel has determined to grant the Company['’]s request for an? (?:further )?exception, extending the deadline (?:for the Company )?to demonstrate compliance with the Bid Price Rule to {DAY}"),
    (BID, "exchange_restored", rf"On {DAY}, the Company received a letter from Nasdaq confirming that the Company (?:had )?regained compliance with the minimum bid price requirement"),
    (BID, "initial_window", rf"On {DAY}, [^.]{{1,150}}(?:Inc\. )?.{{0,220}}?received a written notice.{{0,800}}?minimum bid price.{{0,430}}?180 calendar days in which to regain compliance, or until {DAY}"),
    (BID, "possible_only", r"may be eligible for an additional 180 calendar day compliance period"),
    ("nasdaq.equity", "issuer_claim", r"the Company believes that it has regained compliance with the stockholders’ equity requirement"),
    ("split.approval", "authorized", rf"we have obtained stockholder approval to authorize the board of directors to implement a reverse stock split in its discretion, in a ratio of up to 1-for-(\d+) \(such shareholder approval to be effective {DAY}"),
    ("debt.hawk", "amended", rf"on {DAY}, of an existing .{{0,180}}?Hawk Facility.{{0,180}}?extending the maturity date of the Hawk Facility to {DAY}"),
    ("debt.notes.unlinked", "conditional", rf"The Notes will mature on {DAY}, provided, however, that in the event that we obtain the Stockholder Approval and we have not received any notice from the NYSE American that we are not in compliance with their market rules, then the Notes will mature on {DAY}"),
    ("nasdaq.panel", "pending", r"remain stayed pending the Panel’s written decision"),
    (BID, "closed_notice", rf"On {DAY}, Nasdaq sent a notice stating that the Company regained compliance with the Minimum Bid Price Requirement.{{0,260}}?Nasdaq has closed this matter"),
]
HOLD = {"possible_only", "issuer_claim", "conditional", "pending", "undated"}


def iso(s):
    return datetime.strptime(s, "%B %d, %Y").date().isoformat()


def extract(doc, text):
    """Input is a normalized primary document. Unmatched prose is not negative evidence."""
    out, seen = [], set()
    for topic, state, pattern in PATTERNS:
        for m in re.finditer(pattern, text):
            args = m.groups()
            if (topic, state, args) in seen:
                continue
            seen.add((topic, state, args))
            observed = due = cap = alternative = effective = None
            if state == "authorized":
                cap, effective = int(args[0]), iso(args[1])
                check(cap > 1, "split cap")
            elif state == "conditional":
                due, alternative = map(iso, args)
            elif args:
                observed = iso(args[0])
                if len(args) == 2:
                    due = iso(args[1])
            out.append(dict(cik=doc["cik"], symbol=doc["symbol"], source=doc["acc"],
                            known=doc["accepted"], topic=topic, state=state,
                            event=observed, due=due, conditional_due=alternative,
                            limit=cap, effective=effective, span=list(m.span())))
    return out


def history(rows, cutoff):
    end = timestamp(cutoff)
    latest, audit, conflicts = {}, [], set()
    ordered = sorted((r for r in rows if timestamp(r["known"]) <= end),
                     key=lambda r: (timestamp(r["known"]), r["source"], r["span"]))
    for r in ordered:
        key = (r["cik"], r["topic"])
        check(all(key) and r["source"], "identity")
        prev = latest.get(key)
        event = date.fromisoformat(r["event"]) if r["event"] else None
        if r["state"] in HOLD:
            action = "review"
        elif not event:
            action = "approval_only" if r["state"] == "authorized" else "review"
        elif event > timestamp(r["known"]).date() or (r["due"] and date.fromisoformat(r["due"]) < event):
            action = "review"
        elif prev and r["event"] < prev["event"]:
            action = "historical"
        elif prev and r["event"] == prev["event"]:
            if (r["state"],r["due"]) == (prev["state"],prev["due"]):
                action = "repeat"
            else:
                action = "conflict"
                conflicts.add(key)
        else:
            action = "replace" if prev else "record"
            latest[key] = r
            conflicts.discard(key)
        audit.append(dict(**r, action=action, prior=prev["source"] if prev else None))
    return dict(audit=audit, active=[latest[k] for k in sorted(latest) if k not in conflicts],
                blocked=sorted(conflicts))


def run(raw, cutoff):
    check(sha(raw) == DIGEST, "manifest")
    cfg = json.loads(raw)
    check(timestamp(cutoff) <= timestamp(cfg["asof"]+"T23:59:59Z"), "sample end")
    store = Store("rawD9")
    rows, docs, unmatched = [], {}, []
    for d in cfg["docs"].values():
        if timestamp(d["accepted"]) > timestamp(cutoff):
            continue
        key, url = document(d["cik"], d["acc"])
        data = store.request(key, url)
        check(store.used[key] == d["meta"] and timestamp(d["accepted"]) <=
              timestamp(d["meta"]["received"]) <= timestamp(cfg["cutoff"]), "source")
        [(part,_,text)] = [p for p in split_submission(data,d["cik"],d["acc"],d["form"],d["primary"]) if p[0]["main"]]
        check(part["name"] == d["part"] and not part["name_conflict"] and text, "primary")
        docs[d["acc"]] = d
        found = extract(d,text)
        if not found:
            unmatched.append(d["acc"])
        rows.extend(found)
    return dict(cutoff=cutoff, retrospective_only=True, sources=docs, unmatched=unmatched,
                **history(rows,cutoff))


if __name__ == "__main__":
    print(json.dumps(run(Path("inputD9.json").read_bytes(), sys.argv[1]), indent=2, sort_keys=True))
