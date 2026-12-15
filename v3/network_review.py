"""Offline role-separated disclosure links. No return labels, positions or rankings."""
import json
import re
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from xml.etree.ElementTree import ParseError

from backfill import times
from contracts import timestamp
from filing_text import split_submission
from ownership import parse
from sources import document
from transport import Store, check, encode, now, sha


def repeat(edges, cutoff):
    """Collapse disclosures by issuer. Preserve evidence and role distinctions."""
    by_entity = defaultdict(dict)
    limit = timestamp(cutoff)
    for e in edges:
        if timestamp(e["known"]) > limit:
            continue
        node = (e["type"], e["key"])
        group = by_entity[node].setdefault(e["cik"], defaultdict(set))
        group[e["role"]].add(e["acc"])
    return [dict(type=k[0], key=k[1], issuers={
        c: {role: sorted(refs) for role, refs in roles.items()}
        for c, roles in v.items()})
        for k, v in sorted(by_entity.items()) if len(v) > 1]


def pair_features(edges, cutoff):
    """First time a shared link can be observed from accepted filings."""
    from itertools import combinations
    first = {}
    for e in edges:
        if timestamp(e["known"]) > timestamp(cutoff):
            continue
        k = e["type"], e["key"], e["cik"]
        if k not in first or timestamp(e["known"]) < timestamp(first[k]["known"]):
            first[k] = e
    pairs = []
    for node in repeat(edges, cutoff):
        for left, right in combinations(sorted(node["issuers"]), 2):
            refs = [first[node["type"], node["key"], c] for c in (left, right)]
            pairs.append(dict(left=left, right=right, type=node["type"], key=node["key"],
                              known=max((v["known"] for v in refs), key=timestamp),
                              first_sources=[v["acc"] for v in refs]))
    return pairs


def reporter(body, d):
    data = parse(body, d["cik"], d["form"], d["filed"])
    if data["status"] != "review":
        return dict(status="issuer_mismatch", actual=data["issuer"])
    ids = re.findall(rb"<cik>(\d{10})</cik>", body)
    names = [p["name"] for p in data["people"]]
    dates = re.findall(rb"purchased on ([A-Z][a-z]+ \d+, \d{4})", body)
    chronology = any(datetime.strptime(v.decode(), "%B %d, %Y").date().isoformat()
                     > data["event"] for v in dates)
    result = dict(status="review", event=data["event"], names=names,
                  chronology_review=chronology)
    if len(ids) == len(names) == 1 and int(ids[0]):
        result["key"] = ids[0].decode() + "/" + " ".join(names[0].upper().split())
    return result


def role_match(t, spec):
    name, role, phrase = spec
    check(role in ("placement", "sales", "underwriter"), "role")
    check(name and name in phrase and t.count(phrase) == 1, "ambiguous agent")
    label = {"placement": "placement agent", "underwriter": "underwriter",
             "sales": "sales agent"}[role]
    check(label in phrase.lower(), "role phrase")
    pos = t.index(phrase)
    return dict(key=name, role=role, span=[pos, pos + len(phrase)])


def clauses(t):
    reset = re.search(r"lowest (?:VWAP|volume-weighted average price).{0,170}?"
                      r"five consecutive trading days immediately preceding.{0,65}?"
                      r"five consecutive trading days immediately following", t, re.I)
    if not reset:
        return None
    preserve = re.search(r"number of (?:Class A Ordinary )?shares issuable under the "
                         r"(?:Common )?Warrants will be increased such that the aggregate "
                         r"exercise price.{0,180}?shall be equal to the aggregate exercise price",
                         t[reset.end():reset.end()+1900], re.I)
    if preserve:
        return [reset.start(), reset.end() + preserve.end()]


def snapshot(t):
    """Explicit issuer-reported post-adjustment balance. Never subtract twice."""
    m = re.search(r"The Event Market Price is US\$(\d+\.\d+),.{0,240}?"
                  r"During the Share Combination Adjustment Period, certain holders "
                  r"exercised the warrants for cash and the Company issued ([\d,]+) "
                  r"Class A ordinary shares\. As of the date of this report, "
                  r"(?:and )?the Company has outstanding Ordinary Warrants to purchase "
                  r"up to approximately ([\d,]+)\.", t)
    if m:
        return dict(price_usd=m[1], issued=int(m[2].replace(",", "")),
                    reported_remaining_approx=int(m[3].replace(",", "")),
                    span=list(m.span()), current_remaining=None)


def run(paths, pin, root):
    data = [Path(p).read_bytes() for p in paths]
    check(sha(encode([sha(b) for b in data])) == pin, "pin")
    cfg, agents = map(json.loads, data)
    check(timestamp(cfg["cutoff"]) <= timestamp(now()), "future")
    st = Store(root)
    docs, edges, used = {}, [], set()
    for key, d in cfg["rows"].items():
        c, a = d["cik"], d["acc"]
        check(key == c + "/" + a and cfg["ids"][c] == d["symbol"], "identity")
        k, url = document(c, a)
        raw = st.request(k, url)
        check(st.used[k] == d["source"], "capture")
        times(d, d["source"], cfg["asof"], cfg["cutoff"])
        row = docs[key] = dict(symbol=d["symbol"], form=d["form"], filed=d["filed"],
                               accepted=d["accepted"], source=d["source"])
        base = dict(cik=c, acc=a, known=d["accepted"])
        try:
            parts = list(split_submission(raw, c, a, d["form"], d["primary"]))
            (part, body, t), = [p for p in parts if p[0]["main"]]
            check(not part["name_conflict"], "primary name")
            if d["form"].startswith("SCHEDULE"):
                info = reporter(body, d)
                row["reporter"] = info
                check(info["status"] == "review", "issuer mismatch")
            else:
                check(t, "empty text")
        except (ValueError, ParseError) as exc:
            row["quarantine"] = str(exc)
            continue
        row["url"] = url.rsplit("/", 1)[0] + "/" + part["name"]
        if "reporter" in row:
            if "key" in info:
                edges.append(base | dict(type="single_filer_name", role="reporter",
                                         key=info["key"]))
            continue
        row["text_sha256"] = sha(t.encode())
        if key in agents:
            agent = role_match(t, agents[key])
            row["agent"] = agent
            edges.append(base | dict(type="reviewed_name") | agent)
            used.add(key)
        spans = clauses(t)
        if spans:
            edges.append(base | dict(type="clause", key="five_before_after_preserve",
                                     role="text_candidate", span=spans))
        reported = snapshot(t)
        if reported:
            row["snapshot"] = reported
    check(set(agents) == used, "unresolved agent")
    return dict(pin=pin, cutoff=cfg["cutoff"], asof=cfg["asof"], ids=cfg["ids"],
                docs=docs, edges=edges, pairs=pair_features(edges, cfg["cutoff"]),
                repeats=repeat(edges, cfg["cutoff"]))


if __name__ == "__main__":
    sys.stdout.buffer.write(encode(run(sys.argv[1:3], *sys.argv[3:])))
