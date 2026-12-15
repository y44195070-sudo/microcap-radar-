"""Offline reporting-person links, transaction reference prices and dated supply evidence."""

import argparse
import json
import re
import xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import datetime
from decimal import Decimal as D
from pathlib import Path

from contracts import timestamp
from filing_text import split_submission
from ownership import bounds, identity, parse, qty, read
from sources import document
from transport import Store, check, encode, now, sha


def key(person):
    if person["owner_cik"]:
        return "cik:" + identity(person["owner_cik"])
    return "name_only:" + " ".join(person["name"].upper().split())


def economics(shares, price, targets):
    n, p = D(shares), D(price)
    check(n.is_finite() and p.is_finite() and n > 0 and p > 0, "quantity and price")
    out = {}
    for target in targets:
        x = D(target)
        check(x.is_finite() and x >= 0, "target")
        out[str(target)] = str(n * (x - p))
    return dict(
        reference=str(p), gross=str(n * p), conditional_pnl=out, position_cost=None
    )


def diluted_range(extra, bound):
    check(
        type(extra) is int and extra >= 0 and 0 <= bound["lower"] <= bound["upper"],
        "bounds",
    )

    def pct(n):
        return None if not n else round(extra * 100 / n, 5)

    return {"min_pct": pct(bound["upper"]), "max_pct": pct(bound["lower"])}


def lots(t, source):
    # Restrict this grammar to an explicit closing and reconciled one-to-one exchange.
    cover = re.search(
        r"([\d,]+) Pubco Ordinary Shares and [\d,]+ Pubco Class F Shares outstanding as of ([A-Za-z]+ \d+, \d{4})",
        t,
    )
    dist = re.search(
        r"distribution of an aggregate of ([\d,]+) CAC Ordinary Shares.{0,135}?of which ([\d,]+) CAC Ordinary Shares were forfeited at the Closing",
        t,
    )
    lock = re.search(
        r"aggregate of ([\d,]+) CAC Ordinary Shares held by recipients.{0,120}?were released from the applicable lock-up restrictions. An aggregate of ([\d,]+) CAC Ordinary Shares held by such recipients will remain subject",
        t,
    )
    exchange = re.search(
        r"At the Closing, an aggregate of ([\d,]+) CAC Ordinary Shares.{0,65}?were exchanged for ([\d,]+) Pubco Ordinary Shares",
        t,
    )
    if not all((cover, dist, lock, exchange)):
        return None
    n = lambda x: int(x.replace(",", ""))
    total, forfeit, released, held = map(n, [*dist.groups(), *lock.groups()])
    check(
        total == forfeit + released + held
        and n(exchange[1]) == n(exchange[2]) >= held + released,
        "lot reconciliation",
    )
    day = datetime.strptime(cover[2], "%B %d, %Y").date().isoformat()
    basis = source + "/ordinary"
    lot = dict(
        asof=day,
        basis=basis,
        source=source,
        lot="sponsor_unreleased",
        shares=held,
        state="restricted",
        disjoint=True,
    )
    span = bounds(n(cover[1]), [lot], basis=basis, asof=day)
    return dict(
        asof=day,
        ordinary=n(cover[1]),
        distributed=total,
        forfeited=forfeit,
        released=released,
        restricted=held,
        span=span,
        offsets=[m.start() for m in (cover, dist, lock, exchange)],
    )


def price_rows(body):
    root = ET.fromstring(
        body.strip().removeprefix(b"<XML>").removesuffix(b"</XML>").strip()
    )
    for el in root.iter():
        el.tag = el.tag.split("}")[-1]
    return [
        qty(read(x, "transactionAmounts/transactionPricePerShare/value"))
        for x in root.findall("nonDerivativeTable/nonDerivativeTransaction")
    ]


def load_pinned(path, pin):
    b = path.read_bytes()
    check(sha(b) == pin, "digest mismatch")
    return json.loads(b)


def run(folder, inputs, pin):
    config = load_pinned(inputs, pin)
    cut = timestamp(config["cutoff"])
    check(cut <= timestamp(now()), "future cutoff")
    groups = defaultdict(list)
    issuers = {}
    trades = []
    for spec in config["groups"]:
        owner = load_pinned(folder / spec["data"], spec["sha"])
        desc = json.loads((folder / spec["manifest"]).read_bytes())
        check(
            sha(encode(desc)) == owner["pin"] and timestamp(owner["cutoff"]) <= cut,
            "owner pin",
        )
        store = Store(folder / spec["store"])
        for s, x in owner["issuers"].items():
            c = x["cik"]
            check(s not in issuers, "duplicate symbol")
            issuers[s] = dict(
                cik=c,
                current_float=None,
                eligible=False,
                level="unresolved",
                observations=[],
            )
            for a, r in x["documents"].items():
                if r["status"] != "review":
                    continue
                k, u = document(c, a)
                raw = store.request(k, u)
                meta = store.used[k]
                check(
                    meta == desc["sources"][k]
                    and timestamp(r["accepted"]) <= timestamp(meta["received"]) <= cut,
                    "source",
                )
                part = r["part"]
                body = raw[part["offset"] : part["offset"] + part["size"]]
                check(sha(body) == part["sha256"], "body")
                parsed = parse(body, c, r["form"], r["filed"])
                check(
                    parsed["status"] == "review" and parsed["people"] == r["people"],
                    "identity",
                )
                ref = dict(
                    symbol=s,
                    cik=c,
                    acc=a,
                    source=meta,
                    event=r["event"],
                    filed=r["filed"],
                    form=r["form"],
                )
                for h in r["people"]:
                    groups[key(h)].append(ref | {"person": h})
                if r["form"] != "4":
                    continue
                rows = [
                    e
                    for e in parsed["entries"]
                    if e["category"] == "nonDerivative" and e["action"] == "Transaction"
                ]
                for i, (e, p) in enumerate(zip(rows, price_rows(body), strict=True)):
                    if e["code"] not in ("P", "S", "J"):
                        continue
                    item = (
                        ref
                        | e
                        | dict(
                            row=i,
                            price=p,
                            people=[key(h) for h in r["people"]],
                            model=None,
                        )
                    )
                    if (
                        e["code"] == "P"
                        and e["direction"] == "A"
                        and e["date"]
                        and p
                        and e["change"]
                        and D(p) > 0
                        and D(e["change"]) > 0
                    ):
                        item["model"] = economics(
                            e["change"],
                            p,
                            [D(p) * x for x in (D("0.5"), D("1"), D("2"))],
                        )
                    trades.append(item)
    base = load_pinned(folder / config["capital"], config["capital_sha"])
    stores = [Store(folder / r) for r in config["roots"]]
    for s, x in base["issuers"].items():
        issuer = issuers[s]
        for a, r in x["documents"].items():
            if "quarantine" in r:
                continue
            k, u = document(issuer["cik"], a)
            st = next(
                z for z in stores if (z.root / "records" / (k + ".json")).exists()
            )
            raw = st.request(k, u)
            check(
                st.used[k] == r["source"]
                and timestamp(r["accepted"])
                <= timestamp(st.used[k]["received"])
                <= cut,
                "capital source",
            )
            for part, _, t in split_submission(raw, issuer["cik"], a, r["form"], ""):
                if not t:
                    continue
                ref = dict(
                    acc=a,
                    source=r["source"],
                    filed=r["filed"],
                    part=part["sequence"],
                    text_hash=sha(t.encode()),
                )
                if part["main"] and r["form"] == "20-F":
                    bound = lots(t, a)
                    if bound:
                        check(bound["asof"] <= r["filed"], "future anchor")
                        issuer["level"] = "historical_partial"
                        issuer["observations"].append(ref | bound)
                for m in re.finditer(
                    r"(?<![\d,.])([1-9]\d{0,2}(?:,\d{3})+) ((?:Class [A-Z] )?(?:Ordinary |Common )?Shares) (?:are )?held by non-affiliates|Nasdaq staff calculated the Company.s publicly held shares as ([\d,]+\d)",
                    t,
                    re.I,
                ):
                    if issuer["level"] == "unresolved":
                        issuer["level"] = "proxy_only"
                    issuer["observations"].append(
                        ref
                        | dict(
                            metric="listing" if m[3] else "nonaffiliate",
                            security=m[2],
                            count=int((m[3] or m[1]).replace(",", "")),
                            offset=m.start(),
                            context=t[max(0, m.start() - 90) : m.end() + 80],
                        )
                    )
    links = {k: v for k, v in groups.items() if len({x["cik"] for x in v}) > 1}
    return dict(
        pin=pin, cutoff=config["cutoff"], issuers=issuers, links=links, trades=trades
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("config", type=Path)
    p.add_argument("pin")
    p.add_argument("out", type=Path)
    a = p.parse_args()
    result = run(a.config.parent, a.config, a.pin)
    with a.out.open("xb") as f:
        f.write(encode(result))
