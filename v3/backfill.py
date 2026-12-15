"""Offline audit of the follow-up queue. No trading or availability decisions."""
import json
import re
import sys
from pathlib import Path

from contracts import timestamp
from filing_text import split_submission, visible
from sources import document
from transport import Store, check, encode, now, sha

PATTERNS = {
    "cash_flow": r"\bnet cash.{0,65}?operating activities\b",
    "balance": r"\b(?:balance sheets?|statements? of financial position)\b",
    "net_proceeds": r"\bnet proceeds\b",
    "resale": r"\bre-?sale\b",
    "warrant": r"\bwarrants?\b",
    "atm": r"\bat[ -]the[ -]market\b|\bATM offering\b",
    "equity_line": r"\bequity line\b|\bELOC\b|\bstandby equity purchase\b",
    "convertible": r"\bconvertible (?:promissory )?(?:debt|bonds?|debentures?|notes?)\b",
    "reset": r"\b(?:reset|full ratchet|price protection|alternate conversion price)\b",
}


def evidence(part, text):
    hits = {}
    for tag, pattern in PATTERNS.items():
        match = re.search(pattern, text, re.I)
        if match:
            hits[tag] = list(match.span())
    return dict(part=part, text_sha256=sha(text.encode()), mentions=hits)


def audit(raw, cik, acc, d):
    try:
        parts = []
        for part, _, t in split_submission(raw, cik, acc, d["form"], d["primary"]):
            check(not part["name_conflict"], "primary mismatch")
            if t:
                parts.append(evidence(part, t))
        check(any(p["part"]["main"] for p in parts), "empty primary")
        return dict(status="parsed", parts=parts)
    except (ValueError, UnicodeError) as e:
        return dict(status="quarantine", reason=str(e), parts=[])


def compare(raw, primary, cik, acc, d):
    head, _, chunk = raw.partition(b"<DOCUMENT>")
    for k, v in [(b"ACCESSION NUMBER", acc), (b"CENTRAL INDEX KEY", cik)]:
        check(re.search(k + rb":\s*" + re.escape(v.encode()) + rb"\s", head), "identity")
    count = re.search(rb"PUBLIC DOCUMENT COUNT:\s*([0-9]+)", head)
    check(count and raw.rstrip().endswith(b"</SEC-DOCUMENT>"), "header")
    meta, sep, body = chunk.partition(b"</DOCUMENT>")[0].partition(b"<TEXT>")
    check(sep and b"</TEXT>" in body, "primary boundary")
    for k, v in [("TYPE", d["form"]), ("SEQUENCE", "1"), ("FILENAME", d["primary"])]:
        check(re.findall(rb"(?m)^<" + k.encode() + rb">([^\r\n]+)", meta)
              == [v.encode()], "primary identity")
    b = body.partition(b"</TEXT>")[0].strip()
    text = visible(b.removeprefix(b"<XBRL>").removesuffix(b"</XBRL>").strip())
    other = visible(primary)
    return dict(status="quarantine", declared=int(count[1]),
                actual=raw.count(b"<DOCUMENT>"), same_visible=bool(text and text == other),
                embedded_hash=sha(text.encode()), standalone_hash=sha(other.encode()))


def times(d, src, asof, cutoff):
    check(d["filed"] <= asof and timestamp(d["accepted"]) <=
          timestamp(src["received"]) <= timestamp(cutoff), "time")


def locate(st, cik, acc):
    key, url = document(cik, acc)
    if (st.root / "records" / (key + ".json")).exists():
        return key, url
    alt = "alt_" + cik + "_" + acc
    if (st.root / "records" / (alt + ".json")).exists():
        return alt, url.rsplit("/", 2)[0] + "/" + acc + ".txt"
    return key, url


def run(paths, root, pin, cutoff):
    blobs = [Path(p).read_bytes() for p in paths]
    check(sha(encode([sha(b) for b in blobs])) == pin, "pin")
    r, base, idx = map(json.loads, blobs)
    check(all(r[k] == base[k] for k in ("asof", "cutoff")) and
          timestamp(r["cutoff"]) <= timestamp(cutoff) <= timestamp(now()), "scope")
    st = Store(root)
    rows = {}
    for s, x in r["review"].items():
        c = base["issuers"][s]["cik"]
        for mode in ("missing_later", "quarantine"):
            for y in x[mode]:
                a = y["acc"]
                check(a not in rows, "duplicate accession")
                d = idx[c][a]
                key, url = locate(st, c, a)
                if mode == "missing_later":
                    check(all(d[k] == y[k] for k in ("form", "filed"))
                          and d["filed"] <= r["asof"], "index")
                    if not (st.root / "records" / (key + ".json")).exists():
                        rows[a] = dict(symbol=s, cik=c, filed=d["filed"],
                                       accepted=d["accepted"], form=d["form"], source=None,
                                       url=url, queue=mode, eligible=False, current_cash=None,
                                       status="missing", parts=[])
                        continue
                raw = st.request(key, url)
                src = st.used[key]
                times(d, src, r["asof"], cutoff)
                if mode == "missing_later":
                    result = audit(raw, c, a, d)
                else:
                    check(src == y["source"] and y["reason"] == "document count", "old")
                    pk = "primary_" + c + "_" + a
                    b = st.request(pk, url.rsplit("/", 1)[0] + "/" + d["primary"])
                    times(d, st.used[pk], r["asof"], cutoff)
                    result = compare(raw, b, c, a, d) | {"standalone": st.used[pk]}
                rows[a] = dict(symbol=s, cik=c, filed=d["filed"], accepted=d["accepted"],
                               form=d["form"], source=src, queue=mode, eligible=False,
                               current_cash=None) | result
    return dict(asof=r["asof"], cutoff=cutoff, pin=pin, rows=rows)


if __name__ == "__main__":
    sys.stdout.buffer.write(encode(run(sys.argv[1:4], *sys.argv[4:])))
