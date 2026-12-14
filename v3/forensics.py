"""Offline, evidence-only review. No assumption of tradable supply."""

import argparse
import json
import re
from collections import defaultdict
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

from collector import acquire, content_id
from contracts import timestamp
from cover import parse_cover
from filing_text import effect_fields, split_submission
from sources import document
from transport import Store, check, encode, now, sha

RULES = {
    "ATM": r"at.the.market (?:offering|sales|equity)|ATM (?:program|offering|agreement)",
    "shelf": r"shelf registration",
    "ELOC": r"equity (?:line|purchase agreement)|standby equity",
    "PIPE": r"PIPE (?:financing|investment|transaction)|private placement",
    "warrants": r"(?:pre.funded |series [a-z] )?warrants?",
    "convertible": r"convertible (?:notes?|debentures?|preferred|securities)",
    "variable_terms": r"reset (?:date|price)|floor price|full ratchet|variable conversion|anti.dilution|lower of",
    "cap": r"beneficial ownership limitation|exchange cap",
    "covenant": r"negative covenants?|subsequent equity sales",
    "resale": r"resale|selling (?:stock|share|security)holders?",
    "issuance": r"(?:we|the company) issued|issuable upon",
    "exercise": r"exercise price|cashless exercise|upon exercise",
    "lockup": r"lock.up agreement|lock.up period",
    "ownership": r"beneficially own(?:ed|s)?|principal shareholders?",
    "outstanding": r"[\d,]+ (?:class [ab] )?(?:ordinary |common )?shares (?:issued and )?outstanding|shares of common stock outstanding",
    "split": r"reverse (?:stock |share )?split|share consolidation",
    "listing": r"minimum bid price|delisting|regain compliance|minimum market value",
    "event": r"clinical trial|FDA approval|definitive material agreement|material definitive agreement",
    "funding": r"going concern|additional financing",
    "prospectus_hold": r"use of (?:this|the) prospectus is suspended",
    "suspension_scheduled": r"trading [^.]{1,160}will be suspended [^.]{1,90}on [A-Za-z]+ \d+, \d{4}",
    "bid_recovered": r"regained compliance with the minimum bid price requirement",
    "panel_pending": r"remain stayed pending the panel.s written decision",
    "deadline": r"(?:until|by) [A-Za-z]+ \d{1,2}, 20\d\d,? to (?:regain compliance|provide Nasdaq)",
}
PATTERNS = {
    k: re.compile(r"\b(?:" + v + r")\b", re.IGNORECASE) for k, v in RULES.items()
}


def evidence(text):
    for key, p in PATTERNS.items():
        m = p.search(text)
        if m:
            yield {
                "candidate": key,
                "start": m.start(),
                "end": m.end(),
                "quote": text[max(0, m.start() - 110) : m.end() + 160],
            }


def stage(form, n):
    if not re.fullmatch(r"333-\d+(?:-\d+)?", n):
        return None
    if re.fullmatch(r"[SF]-(?:1|3|4|8|11|20)(?:ASR|MEF)?(?:/A)?", form):
        return "amendment" if form.endswith("/A") else "registration"
    if form.startswith("424B"):
        return "prospectus"
    if form.startswith("POS"):
        return "post_effective_filing"
    return {
        "EFFECT": "notice",
        "RW": "withdrawal_request",
        "AW": "amendment_withdrawal",
        "FWP": "free_writing",
    }.get(form)


def facts(data, index, asof):
    rows = defaultdict(list)
    for ns, tags in [
        ("dei", ["EntityCommonStockSharesOutstanding"]),
        (
            "us-gaap",
            [
                "CashAndCashEquivalentsAtCarryingValue",
                "NetCashProvidedByUsedInOperatingActivities",
            ],
        ),
        (
            "ifrs-full",
            ["CashAndCashEquivalents", "CashFlowsFromUsedInOperatingActivities"],
        ),
    ]:
        for tag in tags:
            metric = (
                "shares" if ns == "dei" else "cash" if tag == tags[0] else "operating"
            )
            for unit, items in data.get(ns, {}).get(tag, {}).get("units", {}).items():
                if not (
                    unit == "shares"
                    if metric == "shares"
                    else re.fullmatch("[A-Z]{3}", unit)
                ):
                    continue
                for i, item in enumerate(items):
                    a = item["accn"]
                    if (
                        a not in index
                        or item["filed"] > asof
                        or item["end"] > item["filed"]
                        or item["filed"] != index[a]["filed"]
                    ):
                        continue
                    r = {
                        "acc": a,
                        "end": item["end"],
                        "unit": unit,
                        "value": item["val"],
                        "pointer": [ns, tag, unit, i],
                        "filed": item["filed"],
                    }
                    if metric == "operating":
                        days = (
                            date.fromisoformat(r["end"])
                            - date.fromisoformat(item["start"])
                        ).days + 1
                        if not 60 <= days <= 380:
                            continue
                        r.update(days=days, start=item["start"])
                    rows[metric].append(r)

    def unique(rr):
        if not rr:
            return None
        top = max((r["end"], r.get("days", 0), r["filed"]) for r in rr)
        group = [r for r in rr if (r["end"], r.get("days", 0), r["filed"]) == top]
        return (
            group[0]
            if len({(r["value"], r["unit"], r["acc"]) for r in group}) == 1
            else None
        )

    os = unique(rows["shares"])
    cash = unique(rows["cash"])
    cf = unique(
        [
            r
            for r in rows["operating"]
            if cash
            and all(r[k] == cash[k] for k in ("acc", "unit", "end"))
            and r["pointer"][0] == cash["pointer"][0]
        ]
    )
    months = None
    if cf and cf["value"] < 0 and cash["value"] >= 0:
        months = round(cash["value"] * cf["days"] / (-cf["value"] * 30.4375), 2)
    return {
        "reported_os": os,
        "cash": cash,
        "operating": cf,
        "historical_months_estimate": months,
        "actual_float": None,
    }


def read(store, key):
    raw = (store.root / "raw" / store.used[key]["sha256"]).read_bytes()
    check(sha(raw) == store.used[key]["sha256"], "changed raw")
    return json.loads(raw)


def validate(times, cutoff):
    stop = timestamp(cutoff)
    check(
        stop <= timestamp(now()) and all(timestamp(t) <= stop for t in times),
        "outside observation window",
    )


def run(cap, extra, pin, cutoff):
    base = Store(cap)
    manifest = json.loads((cap / "manifest.json").read_bytes())
    desc, _summary, files, docs, _ = acquire(
        base, manifest["asof"], manifest["sessions"]
    )
    check(desc == manifest, "capture mismatch")
    more = Store(extra)
    supplement = json.loads((extra / "manifest.json").read_bytes())
    check(sha(encode([desc, supplement])) == pin, "input pin mismatch")
    validate(
        [m["received"] for m in [*base.used.values(), *supplement.values()]], cutoff
    )
    selected = {(c, a): base for c, a, *_ in docs}
    for key in supplement:
        prefix, c, a = key.split("_")
        check(prefix == "doc" and (c, a) not in selected, "duplicate document")
        more.request(*document(c, a))
        selected[c, a] = more
    check(more.used == supplement, "extra mismatch")
    by_cik = defaultdict(dict)
    chains = defaultdict(list)
    pages = {}
    for c, a, f, d, t, pr, h, k, i in files:
        if k not in pages:
            data = read(base, k)
            pages[k] = data["filings"]["recent"] if "filings" in data else data
        n = pages[k]["fileNumber"][i] or ""
        item = {
            "acc": a,
            "form": f,
            "filed": d,
            "accepted": t,
            "primary": pr,
            "number": n,
            "source": k,
            "row": i,
            "stage": stage(f, n),
            "parsed": (c, a) in selected,
        }
        by_cik[c][a] = item
        if item["stage"]:
            chains[c + "/" + n].append(item)
    financial = {}
    for r in desc["seed"]:
        c = r["cik"]
        k = "facts_" + c
        financial[r["symbol"]] = dict(
            cik=c, source=k, **facts(read(base, k)["facts"], by_cik[c], desc["asof"])
        )
    parts = []
    hits = []
    for (c, a), s in sorted(selected.items()):
        row = by_cik[c][a]
        key, url = document(c, a)
        check(
            timestamp(row["accepted"]) <= timestamp(s.used[key]["received"]),
            "premature capture",
        )
        raw = s.request(key, url)
        for part, body, text in split_submission(
            raw, c, a, row["form"], row["primary"]
        ):
            check(
                sha(raw[part["offset"] : part["offset"] + part["size"]])
                == part["sha256"],
                "offset",
            )
            part.update(source=key, text_hash=sha(text.encode()) if text else None)
            if part["main"] and row["form"] == "EFFECT":
                row["notice_xml"] = effect_fields(body, c, row["number"])
            if text:
                if part["main"] and row["stage"] in (
                    "registration",
                    "amendment",
                    "prospectus",
                ):
                    part["cover_candidate"] = parse_cover(text)
                for hit in evidence(text):
                    hits.append(dict(part=len(parts), **hit))
                    if hit["candidate"] == "prospectus_hold":
                        row["hold_review"] = True
            parts.append(part)
    for chain in chains.values():
        chain.sort(key=lambda x: timestamp(x["accepted"]))
    return {
        "meta": {
            "batch": content_id(desc),
            "asof": desc["asof"],
            "cutoff": cutoff,
            "pin": pin,
            "filings": len(files),
            "submissions": len(selected),
            "scope": "review_only",
        },
        "sources": {**base.used, **more.used},
        "index": by_cik,
        "chains": chains,
        "financial": financial,
        "parts": parts,
        "candidates": hits,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for arg in ["capture", "extra", "out"]:
        p.add_argument("--" + arg, type=Path, required=True)
    for arg in ["pin", "cutoff"]:
        p.add_argument("--" + arg, required=True)
    a = p.parse_args()
    check(not a.out.exists(), "target exists")
    result = run(a.capture, a.extra, a.pin, a.cutoff)
    with TemporaryDirectory(dir=a.out.parent) as tmp:
        dest = Path(tmp) / "result"
        dest.mkdir()
        for name, data in result.items():
            (dest / (name + ".json")).write_bytes(encode(data))
        dest.rename(a.out)
    print(result["meta"])
