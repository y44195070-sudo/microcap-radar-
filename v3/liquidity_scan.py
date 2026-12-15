import json
import re
import sys
from pathlib import Path

from contracts import timestamp
from filing_text import split_submission
from forensics import facts
from liquidity import money, quarter, runway
from sources import document
from transport import Store, check, encode, now, sha

TOTAL = "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"
TAGS = [
    TOTAL,
    TOTAL + "IncludingDisposalGroupAndDiscontinuedOperations",
    "RestrictedCash",
    "RestrictedCashAndCashEquivalents",
    "RestrictedCashCurrent",
    "RestrictedCashNoncurrent",
    "MarketableSecuritiesCurrent",
    "LiabilitiesCurrent",
    "ShortTermBorrowings",
    "NotesPayableCurrent",
    "LongTermDebtCurrent",
    "SecuredDebtCurrent",
    "ConvertibleNotesPayableCurrent",
    "ShorttermBorrowings",
    "CurrentLiabilities",
]


def balances(data, c):
    ns = c["pointer"][0]
    fields = {}
    for tag in TAGS:
        rr = data[ns].get(tag, {}).get("units", {}).get(c["unit"], [])
        rows = [
            (i, r["val"])
            for i, r in enumerate(rr)
            if "start" not in r
            and (r["accn"], r["end"], r["filed"]) == (c["acc"], c["end"], c["filed"])
        ]
        if rows:
            fields[tag] = {
                "value": rows[0][1] if len({v for i, v in rows}) == 1 else None,
                "rows": [i for i, v in rows],
            }
    totals = {v["value"] for k, v in fields.items() if k.startswith(TOTAL)}
    restricted = {
        v["value"]
        for k, v in fields.items()
        if k in ("RestrictedCash", "RestrictedCashAndCashEquivalents")
    }
    status = "incomplete"
    if (
        None in totals | restricted
        or len(totals) > 1
        or len(restricted) > 1
        or totals
        and (
            money(next(iter(totals))) < money(c["value"])
            or (
                restricted
                and money(next(iter(totals)))
                != money(c["value"]) + money(next(iter(restricted)))
            )
        )
    ):
        status = "conflict"
    elif totals and restricted:
        status = "reconciled"
    return fields, status


def context(t):
    patterns = {
        "not_raised": r"substantial doubt .{0,110}?was not raised",
        "raised_candidate": r"(?:these (?:conditions|factors)(?: and events)? raise|concluded that there is|do not alleviate) substantial doubt (?:regarding|about)",
        "maturity_candidate": r"(?:matures on|maturity date (?:is|of)) [A-Za-z]+ \d+, 20\d\d",
        "prepayment": r"mandatory prepayments? (?:equal to|of) [\d.]+%",
        "subsequent": r"subsequent to [a-z]+ \d+, 20\d\d.{0,180}?net proceeds of (?:approximately )?\$[\d,]+",
        "remaining": r"principal balance to approximately \$[\d,]+",
    }
    result = []
    for rule, p in patterns.items():
        for m in re.finditer(p, t, re.IGNORECASE):
            result.append(
                {
                    "rule": rule,
                    "offset": m.start(),
                    "context": t[max(0, m.start() - 150) : m.end() + 210],
                }
            )
    return result


def run(paths, pin, roots):
    blobs = [Path(p).read_bytes() for p in paths]
    check(sha(encode([sha(b) for b in blobs])) == pin, "input")
    fin, index, sources, cap = map(json.loads, blobs)
    cut = timestamp(cap["cutoff"])
    check(cut <= timestamp(now()) and set(fin) == set(cap["issuers"]), "scope")
    stores = [Store(Path(p)) for p in roots]
    out = {}
    for s, x in fin.items():
        key = x["source"]
        src = sources[key]
        cik = x["cik"]
        check(
            src["url"] == f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
            and timestamp(src["received"]) <= cut,
            "facts source",
        )
        raw = json.loads(stores[0].request(key, src["url"]))
        check(stores[0].used[key] == src and int(raw["cik"]) == int(cik), "facts")
        data = raw["facts"]
        idx = index[cik]
        check(
            facts(data, idx, cap["asof"]) | {"source": key, "cik": cik} == x, "replay"
        )
        c, cf = x["cash"], x["operating"]
        r = out[s] = {
            "cik": cik,
            "source": src,
            "cash": c,
            "operating": cf,
            "current_cash": None,
            "eligible": False,
            "history": None,
            "quarter": None,
            "narrative": None,
        }
        if not c:
            continue
        check(
            timestamp(idx[c["acc"]]["accepted"]) <= timestamp(src["received"]), "future"
        )
        fields, status = balances(data, c)
        r.update(fields=fields, reconciliation=status)
        if cf and status != "conflict":
            r["history"] = runway(
                c["value"], cf["value"], cf["days"], c["end"], cap["asof"]
            )
            ns, tag, unit, _ = cf["pointer"]
            q = quarter(cf, data[ns][tag]["units"][unit], idx)
            if q:
                if "prior_acc" in q:
                    check(
                        timestamp(idx[q["prior_acc"]]["accepted"])
                        <= timestamp(src["received"]),
                        "future prior",
                    )
                r["quarter"] = {
                    "flow": q,
                    "scenario": runway(
                        c["value"], q["value"], q["days"], c["end"], cap["asof"]
                    ),
                }
        doc = cap["issuers"][s]["documents"].get(c["acc"])
        if not doc or "quarantine" in doc:
            continue
        name, url = document(cik, c["acc"])
        st = next(y for y in stores if (y.root / "records" / (name + ".json")).exists())
        blob = st.request(name, url)
        check(
            st.used[name] == doc["source"]
            and timestamp(doc["accepted"])
            <= timestamp(doc["source"]["received"])
            <= cut,
            "document",
        )
        part, _, t = next(
            z
            for z in split_submission(blob, cik, c["acc"], doc["form"], "")
            if z[0]["main"]
        )
        r["narrative"] = {
            "name": part["name"],
            "source": doc["source"],
            "text_hash": sha(t.encode()),
            "hits": context(t),
        }
    return {"asof": cap["asof"], "cutoff": cap["cutoff"], "issuers": out, "pin": pin}


if __name__ == "__main__":
    result = run(sys.argv[1:5], sys.argv[5], sys.argv[7:])
    with open(sys.argv[6], "xb") as f:
        f.write(encode(result))
