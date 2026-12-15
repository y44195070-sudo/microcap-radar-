"""Conditional dilution arithmetic and evidence screening. No implied target price."""

import argparse
import json
import re
from datetime import date
from decimal import Decimal as D
from fractions import Fraction
from pathlib import Path

from contracts import timestamp
from filing_text import split_submission
from sources import document
from transport import Store, check, encode, now, sha


def positive(x):
    check(type(x) in (str, int), "decimal string or integer required")
    d = D(x)
    check(d.is_finite() and d > 0, "positive finite input")
    return Fraction(d)


def show(x):
    return str(D(x.numerator) / D(x.denominator))


def adjust(
    quantity, strike, reference, *, mechanism, triggered, floor, price_only=False
):
    """floor=None is unknown, 'none' explicitly assumes no binding floor."""
    q, k, p = map(positive, (quantity, strike, reference))
    check(mechanism in ("issuance", "combination", "fixed"), "mechanism")
    check(type(triggered) is bool and type(price_only) is bool, "explicit terms")
    if triggered and mechanism != "fixed" and p < k:
        if floor is None:
            return {"status": "unknown_floor"}
        k2 = min(k, max(p, positive(floor))) if floor != "none" else p
    else:
        k2 = k
    q2 = q if price_only else q * k / k2
    return {
        "status": "scenario",
        "strike": show(k2),
        "underlying": show(q2),
        "full_cash_gross": show(q2 * k2),
        "share_factor": show(q2 / q),
    }


def combination_window(days, quotes, *, exercise=None, cutoff):
    """Input is the reviewed exchange schedule, adjusted to one share basis."""
    check(len(days) == 11 and days == sorted(set(days)), "expected 11 sessions")
    for day in days:
        date.fromisoformat(day)
    if exercise is not None:
        check(exercise in days[1:], "invalid exercise date")
        days = days[: days.index(exercise)]
    check(days[-1] <= date.fromisoformat(cutoff).isoformat(), "future session")
    check(all(day in quotes for day in days), "missing VWAP")
    return show(min(positive(quotes[d]) for d in days))


def cashless(quantity, strike, reference):
    q, k, p = map(positive, (quantity, strike, reference))
    return {"net_shares": show(max(0, q * (p - k) / p)), "issuer_gross": "0"}


RULES = {
    "issuance_reset": r"dilutive issuance|base share price|full ratchet",
    "quantity_link": r"aggregate (?:exercise )?price .{0,130}?(?:unchanged|equal to the aggregate)",
    "combination_window": r"lowest (?:daily volume weighted average price|VWAP) during the period commencing five",
    "floor_gap": r"\$\[\s*[●*]?\s*\].{0,125}?20% of the closing bid",
    "net_exercise": r"cashless exercise",
    "ownership_cap": r"beneficial ownership limitation",
    "equity_line": r"\bELOC\b|equity line of credit",
    "atm": r"at.the.market (?:offering|sales|issuance)|ATM (?:program|facility)",
    "variable_conversion": r"variable conversion price|conversion price.{0,120}?VWAP",
    "lockup": r"lock.up (?:period|agreement)",
}
P = {k: re.compile(v, re.I) for k, v in RULES.items()}


def scan(t):
    for k, r in P.items():
        match = r.search(t)
        if match:
            yield {
                "rule": k,
                "offset": match.start(),
                "context": t[max(0, match.start() - 110) : match.end() + 155],
            }


def review(previous, roots, pin):
    b = previous.read_bytes()
    check(sha(b) == pin, "digest")
    data = json.loads(b)
    cut = timestamp(data["cutoff"])
    check(cut <= timestamp(now()), "future capture")
    stores = [Store(r) for r in roots]
    out = {}
    for sym, issuer in data["issuers"].items():
        docs = {}
        out[sym] = {
            "documents": docs,
            "float": None,
            "available_capacity": None,
            "eligible": False,
        }
        for a, x in issuer["documents"].items():
            if "quarantine" in x:
                continue
            src = x["source"]
            c = src["url"].split("/data/")[1].split("/")[0].zfill(10)
            key, url = document(c, a)
            s = next(
                s for s in stores if (s.root / "records" / (key + ".json")).exists()
            )
            raw = s.request(key, url)
            check(
                s.used[key] == src
                and timestamp(x["accepted"]) <= timestamp(src["received"]) <= cut,
                "source",
            )
            hits = []
            docs[a] = {"source": src, "filed": x["filed"], "hits": hits}
            for part, _, t in split_submission(raw, c, a, x["form"], ""):
                if not t:
                    continue
                meta = {
                    "file": part["name"],
                    "seq": part["sequence"],
                    "text_hash": sha(t.encode()),
                }
                hits.extend(meta | h for h in scan(t))
    return {"pin": pin, "cutoff": data["cutoff"], "candidates": out}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("previous", type=Path)
    p.add_argument("pin")
    p.add_argument("output", type=Path)
    p.add_argument("roots", nargs="+", type=Path)
    a = p.parse_args()
    result = review(a.previous, a.roots, a.pin)
    with a.output.open("xb") as f:
        f.write(encode(result))
