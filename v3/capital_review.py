"""Build a private historical review queue from Phase 3A and supplemental filings."""

import argparse
import json
import re
from datetime import datetime
from pathlib import Path

from capital import scenario
from contracts import timestamp
from filing_text import split_submission
from forensics import validate
from sources import document
from transport import Store, check, encode, sha

DATE = r"(?:January|February|March|April|May|June|July|August|September|October|November|December) \d{1,2}, 20\d\d"
NUM = r"(?<![\d,.$])(?P<n>[1-9]\d{0,2}(?:,\d{3})+|[1-9]\d{3,})(?![\d,])"
CLASS = r"(?P<security>(?:Class [A-Z] )?(?:ordinary |common )?shares(?: of (?:our |the Company.s )?(?:Class [A-Z] )?common stock)?)"
TAIL = r" (?:were |are )?(?:issued and )?outstanding"
PATTERNS = [
    re.compile(x, re.I)
    for x in [
        NUM + " " + CLASS + TAIL + " as of (?P<day>" + DATE + ")",
        r"as of (?P<day>"
        + DATE
        + r"),? (?:there were |we had |the company had )?"
        + NUM
        + " "
        + CLASS
        + TAIL,
    ]
]
FLAGS = {
    "split": r"reverse (?:stock |share )?split|share consolidation",
    "reset": r"floor price|reset price|exercise price reduction|full ratchet",
    "variable": r"(?:[0-9.]+% of |discount to )[^.]{0,70}VWAP",
    "lock": r"lock.up (?:period|agreement)",
    "facility": r"at.the.market (?:sales|offer|issuance)|equity line|standby equity|ATM program",
    "conversion": r"conversion price of (?:US)?\$[\d.]+",
    "warrant": r"exercise price of (?:US)?\$[\d.]+",
    "approval": r"subject to (?:receipt of )?(?:shareholder|stockholder) approval",
    "balance": r"(?:remaining|available) (?:for sale|under the|to be sold)",
}
RULES = {k: re.compile(v, re.I) for k, v in FLAGS.items()}


def search(t, filed):
    for pattern in PATTERNS:
        for m in pattern.finditer(t):
            try:
                day = datetime.strptime(m["day"], "%B %d, %Y").date().isoformat()
            except ValueError:
                continue
            before = t[max(0, m.start() - 90) : m.start()]
            if day > filed or re.search(
                r"pro forma|assuming|would have|weighted.average|if exercised|will be",
                before,
                re.I,
            ):
                continue
            yield {
                "kind": "os_candidate",
                "day": day,
                "shares": int(m["n"].replace(",", "")),
                "security": m["security"].lower(),
                "start": m.start(),
                "context": before + t[m.start() : m.end() + 70],
            }
    for k, r in RULES.items():
        m = r.search(t)
        if m:
            yield {
                "kind": k,
                "start": m.start(),
                "context": t[max(0, m.start() - 110) : m.end() + 160],
            }


def inputs(root, supp):
    return {
        n: json.loads((root / (n + ".json")).read_bytes())
        for n in ("meta", "index", "financial", "sources")
    } | {"extra": json.loads((supp / "manifest.json").read_bytes())}


def run(root, base, prior, supp, cut, pin):
    data = inputs(root, supp)
    check(sha(encode(data)) == pin, "pin")
    validate(
        [data["meta"]["cutoff"]] + [x["received"] for x in data["extra"].values()], cut
    )
    sources = data["sources"]
    stores = [Store(x) for x in (base, prior, supp)]
    results = {}
    used = set()
    for symbol, f in data["financial"].items():
        c = f["cik"]
        rows = data["index"][c]
        out = {
            "reported_os": f["reported_os"],
            "documents": {},
            "current_os": None,
            "float": None,
            "active_capacity": None,
            "eligible": False,
        }
        results[symbol] = out
        for a, row in rows.items():
            k, url = document(c, a)
            if k in data["extra"]:
                check(k not in sources, "duplicate input")
                used.add(k)
                store = stores[2]
                expected = data["extra"][k]
            elif row["parsed"]:
                store = (
                    stores[0]
                    if (base / "records" / (k + ".json")).exists()
                    else stores[1]
                )
                expected = sources[k]
            else:
                continue
            raw = store.request(k, url)
            check(
                store.used[k] == expected
                and timestamp(row["accepted"])
                <= timestamp(expected["received"])
                <= timestamp(cut),
                "source mismatch",
            )
            doc = {
                "source": expected,
                "form": row["form"],
                "filed": row["filed"],
                "accepted": row["accepted"],
                "hits": [],
            }
            out["documents"][a] = doc
            try:
                parts = list(split_submission(raw, c, a, row["form"], row["primary"]))
            except ValueError as e:
                doc["quarantine"] = str(e)
                continue
            doc["parts"] = len(parts)
            for part, body, t in parts:
                if not t:
                    continue
                meta = {
                    "sequence": part["sequence"],
                    "name": part["name"],
                    "hash": sha(t.encode()),
                }
                doc["hits"].extend(meta | r for r in search(t, row["filed"]))
                if part["main"] and row["form"] == "S-1":
                    example = exercise(t, row["filed"])
                    if example:
                        doc["exercise_scenario"] = example
    check(used == set(data["extra"]), "unindexed input")
    return {"pin": pin, "cutoff": cut, "asof": data["meta"]["asof"], "issuers": results}


def exercise(t, filed):
    from cover import parse_cover

    x = parse_cover(t)
    if not x or not x["balances"] or "common stock" not in x["security"].lower():
        return None
    legs = []
    for row in x["components"]:
        m = re.search(
            "issuable upon the exercise of ([A-Za-z -]+?) warrants",
            row["context"],
            re.I,
        )
        if not m:
            return None
        legs.append((m[1].lower(), row["shares"]))
    if len(set(k for k, n in legs)) != len(legs):
        return None
    for r in search(t, filed):
        if r["kind"] != "os_candidate" or "common stock" not in r["security"]:
            continue
        calc = scenario(r["shares"], legs)
        anchor = f"{calc['if_all_exercised']:,} shares of Common Stock"
        pos = next(
            (
                m.start()
                for m in re.finditer(re.escape(anchor), t)
                if re.search(
                    r"assuming (?:the )?full exercise",
                    t[m.start() : m.start() + 250],
                    re.I,
                )
                and all(k in t[m.start() : m.start() + 250].lower() for k, _ in legs)
            ),
            None,
        )
        if pos is None:
            continue
        return {
            "assumption": "full exercise of listed cover tranches only",
            "base": r,
            "legs": legs,
            "cover_start": x["start"],
            "crosscheck_start": pos,
            **calc,
        }


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for arg in ["root", "base", "prior", "supp", "out"]:
        p.add_argument("--" + arg, type=Path, required=True)
    for arg in ["cut", "pin"]:
        p.add_argument("--" + arg, required=True)
    a = p.parse_args()
    result = run(a.root, a.base, a.prior, a.supp, a.cut, a.pin)
    with a.out.open("xb") as stream:
        stream.write(encode(result))
