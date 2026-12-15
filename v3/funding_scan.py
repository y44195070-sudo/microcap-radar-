import json
import re
import sys
from pathlib import Path

from contracts import timestamp
from filing_text import split_submission
from funding import atm_review, installment_review, warrant_receipt
from sources import document
from transport import Store, check, encode, now, sha

RULES = {
    "conditional_vrt": r"variable rate transaction .{0,85}?for (?P<days>[0-9]+) days after the completion of this offering.{0,72}?starting on the (?P<atm_day>[0-9]+)(?:st|nd|rd|th) day following the completion of this offering.{0,65}?at-the-market offering.{0,120}?at any time.{0,195}?Purchase Agreement",
    "atm_paid": r"Subsequent to (?P<anchor>[A-Za-z]+ \d+, \d{4}), the Company sold [\d,]+ shares of common stock under the ATM Program, generating gross proceeds of approximately \$(?P<gross>[\d,]+) and net proceeds of approximately \$(?P<net>[\d,]+), after deducting .{1,225}?In connection with these sales, the Company made a mandatory prepayment of approximately \$(?P<paid>[\d,]+) under its unsecured promissory note, reducing the outstanding principal balance to approximately \$(?P<left>[\d,]+)\.",
    "matching_note": r"As of (?P<anchor>[A-Za-z]+ \d+, \d{4}), we were also obligated under the .{1,55}?Promissory Note, which had an outstanding principal amount of \$(?P<principal>[\d,]+) and matures on (?P<maturity>[A-Za-z]+ \d+, \d{4})\..{1,160}?we repaid approximately \$(?P<payment>[\d,]+) using proceeds from sales under the ATM Program",
    "advanced": r"first tranche of \$(?P<amount>[\d,]+) \(with respect to \$(?P<face>[\d,]+) of the Principal Amount\) has been advanced to the Company as of (?P<date>[A-Za-z]+ \d+, \d{4})",
    "schedule": r"Minimum Installment Payment due on each of the \w+ \((?P<count>\d+)\) Scheduled Payment Dates from (?P<start>[A-Za-z]+ \d+, \d{4}) through (?P<end>[A-Za-z]+ \d+, \d{4}) shall be \$(?P<payment>[\d,]+\.\d\d)",
    "lender_option": r"second tranche of \$(?P<amount>[\d,]+) .{1,120}?solely at the discretion of the Lender",
    "retired": r"all prior outstanding warrants held by the Lender.{0,140}?are cancelled",
    "new_warrant": r"purchase (?P<shares>[\d,]+) shares of the Company.s common stock .{0,55}?at an exercise price of \$(?P<strike>\d+\.\d+)",
    "note_payment": r"paid in full by the Holder.s issuance and delivery to the Company of the Purchase Note",
    "cashless_option": r"This Warrant may be exercised at any time.{1,65}?by means of a .Cashless Exercise",
    "conditional_line": r"Initial Resale Registration Statement.{1,60}?declared effective by the SEC and a final prospectus",
    "line_cap": r"sell to the Investor up to \$(?P<millions>\d+(?:\.\d+)?) million of its shares of common stock",
    "summary_prior": r"90% of the lowest volume weighted average price.{1,130}?immediately preceding the applicable purchase date",
    "contract_inclusive": r"ninety percent \(90%\) of the lowest daily VWAP over the prior three Trading Days including the VWAP Purchase Date",
    "threshold_exception": r"Sale Price falls below the Threshold Price at any time on a VWAP Purchase Date",
    "conditional_registration": r"remaining capacity under its Equity Subscription Agreement.{1,130}?subject to the filing and effectiveness",
    "atm_exhausted": r"no remaining capacity under the Company.s ATM Agreement",
    "atm_suspended": r"suspended the at.the.market offering of its .{0,65}?common stock",
    "atm_preferred": r"may sell shares of our Series . Preferred Stock for aggregate gross proceeds of \$(?P<amount>[\d,]+\.\d+)",
    "restriction_review": r"(?:shall not|may not|will not) .{0,95}?(?:variable rate transaction|issue or sell any shares|enter into any agreement to issue)",
}
RX = {k: re.compile(p, re.IGNORECASE) for k, p in RULES.items()}


def extract(t):
    for k, p in RX.items():
        for m in p.finditer(t):
            yield {
                "rule": k,
                "values": m.groupdict(),
                "offset": m.start(),
                "context": t[max(0, m.start() - 70) : m.end() + 90],
            }


def run(paths, pin, roots):
    blobs = [Path(x).read_bytes() for x in paths]
    check(sha(encode([sha(b) for b in blobs])) == pin, "input")
    base, cap = map(json.loads, blobs)
    cut = timestamp(base["cutoff"])
    check(
        cut <= timestamp(now())
        and all(base[k] == cap[k] for k in ("asof", "cutoff"))
        and set(base["issuers"]) == set(cap["issuers"]),
        "scope",
    )
    stores = [Store(Path(z)) for z in roots]
    out = {}
    for s, x in base["issuers"].items():
        rec = out[s] = {
            "scanned": 0,
            "documents": {},
            "eligible": False,
            "price_target": None,
            "current_cash": None,
        }
        if not x["history"] or x["history"]["over_120d"]:
            rec["skip"] = "missing_or_old"
            continue
        for a, d in cap["issuers"][s]["documents"].items():
            if "quarantine" in d or d["filed"] <= x["cash"]["end"]:
                continue
            check(
                d["filed"] <= base["asof"]
                and timestamp(d["accepted"])
                <= timestamp(d["source"]["received"])
                <= cut,
                "dates",
            )
            key, url = document(x["cik"], a)
            st = next(
                y for y in stores if (y.root / "records" / (key + ".json")).exists()
            )
            raw = st.request(key, url)
            check(st.used[key] == d["source"], "digest")
            hits = []
            for part, _, t in split_submission(raw, x["cik"], a, d["form"], ""):
                if not t:
                    continue
                meta = {
                    "part": part["sequence"],
                    "name": part["name"],
                    "text_hash": sha(t.encode()),
                }
                hits.extend(meta | h for h in extract(t))
            rec["scanned"] += 1
            doc = rec["documents"][a] = {
                "acc": a,
                "source": d["source"],
                "filed": d["filed"],
                "form": d["form"],
                "hits": hits,
            }
            flags = {h["rule"] for h in hits}
            if {"summary_prior", "contract_inclusive"} <= flags:
                doc["pricing_conflict"] = True
            if d["form"] == "8-K" and "advanced" in flags:
                doc["installment_candidate"] = installment_review(hits, d["filed"])
            warrants = [
                h["values"]
                for h in hits
                if h["rule"] == "new_warrant" and h["part"] == 1
            ]
            if d["form"] == "8-K" and len(warrants) == 1 and "retired" in flags:
                w = warrants[0]
                doc["replacement_review"] = warrant_receipt(
                    int(w["shares"].replace(",", "")),
                    w["strike"],
                    cashless=True if "cashless_option" in flags else None,
                    by_note=True if "note_payment" in flags else None,
                )
            if a == x["cash"]["acc"]:
                rec["atm_candidate"] = atm_review(x, doc, hits, base["cutoff"])
    return {"pin": pin, "cutoff": base["cutoff"], "asof": base["asof"], "issuers": out}


if __name__ == "__main__":
    result = run(sys.argv[1:3], sys.argv[3], sys.argv[5:])
    with open(sys.argv[4], "xb") as f:
        f.write(encode(result))
