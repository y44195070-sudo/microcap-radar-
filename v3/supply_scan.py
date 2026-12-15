"""Review queue for dated supply clauses, pinned to a private capital snapshot."""

import argparse
import json
import re
from pathlib import Path

from balances import observe
from contracts import timestamp
from filing_text import split_submission
from sources import document
from supply import closing, restriction
from transport import Store, check, encode, now, sha

RULES = {
    "zero_atm": r"no remaining capacity under the Company.s ATM Agreement",
    "conditional_line": r"approximately \$[\d,]+ of remaining capacity under its Equity Subscription Agreement.{0,130}subject to the filing and effectiveness",
    "net_only": r"under the ATM Offering and received \$[\d,.]+ in net proceeds",
    "stopped": r"suspended the at.the.market offering",
    "facility_ended": r"(?:purchase agreement|ATM offering) was terminated",
    "remaining": r"we may sell shares of our .{1,60} for aggregate gross proceeds of \$[\d,.]+",
    "paid_note": r"principal and accrued interest on the .{0,55}Convertible Notes was paid in full",
    "discount": r"95%\) of the lesser of .{0,40}average of the three lowest traded prices",
    "floor": r"floor price|not less than .{0,20}per share",
    "issuer_restriction": r"\((\d{1,3})\) days after the Closing Date \(.“?Standstill|\((\d{1,3})\) days after the Closing Date \(the .Standstill Period",
    "insider_lock": r"officers and directors .{0,105}entered into lock.up agreements.{0,260}?\((\d{1,3})\) days following the closing",
    "exceptions": r"restrictions contained in Section [\d.]+ hereof shall not apply",
}
compiled = {k: re.compile(v, re.I) for k, v in RULES.items()}
CLOSE = re.compile(
    r"On ([A-Za-z]+ \d{1,2}, \d{4}), the Company closed the Offering and issued \(i\) ([\d,]+) Class A ordinary shares.{0,100}?including ([\d,]+) Class A Ordinary Shares issued upon the pre-closing exercise of pre-funded warrants\) and \(ii\) pre-funded warrants to purchase up to ([\d,]+) Class A Ordinary Shares.{0,85}?representing an aggregate of ([\d,]+) Class A Ordinary Shares",
    re.I,
)


def extract(t, filed):
    from datetime import datetime

    for obs in observe(t):
        yield {"rule": "balance", **obs}
    for m in CLOSE.finditer(t):
        day = datetime.strptime(m[1], "%B %d, %Y").date().isoformat()
        check(day <= filed, "future closing")
        yield {
            "rule": "closed",
            "day": day,
            "offset": m.start(),
            "context": m[0],
            **closing(*[int(x.replace(",", "")) for x in m.groups()[1:]]),
        }
    for k, p in compiled.items():
        m = p.search(t)
        if not m:
            continue
        hit = {
            "rule": k,
            "offset": m.start(),
            "context": t[max(0, m.start() - 185) : m.end() + 175],
        }
        if k in ("issuer_restriction", "insider_lock"):
            hit["days"] = int(next(g for g in m.groups() if g))
        if k == "conditional_line":
            hit["scale_review"] = bool(re.search("in thousands", t[: m.start()], re.I))
        yield hit


def checkpoints(hits):
    dates = {x["day"] for x in hits if x["rule"] == "closed"}
    if len(dates) != 1:
        return []
    return [
        restriction(
            next(iter(dates)),
            x["days"],
            "issuer" if x["rule"] == "issuer_restriction" else "officers_directors",
        )
        for x in hits
        if "days" in x
    ]


def run(path, pin, roots):
    b = path.read_bytes()
    check(sha(b) == pin, "digest")
    data = json.loads(b)
    cut = timestamp(data["cutoff"])
    check(cut <= timestamp(now()), "future snapshot")
    stores = [Store(x) for x in roots]
    out = {}
    for sym, v in data["issuers"].items():
        docs = {}
        out[sym] = {
            "documents": docs,
            "current_float": None,
            "available_now": None,
            "eligible": False,
        }
        for a, x in v["documents"].items():
            if "quarantine" in x:
                continue
            src = x["source"]
            c = src["url"].split("/data/")[1].split("/")[0].zfill(10)
            key, url = document(c, a)
            st = next(
                s for s in stores if (s.root / "records" / (key + ".json")).exists()
            )
            raw = st.request(key, url)
            check(
                st.used[key] == src
                and timestamp(x["accepted"]) <= timestamp(src["received"]) <= cut,
                "source",
            )
            hits = []
            for part, _, t in split_submission(raw, c, a, x["form"], ""):
                if not t:
                    continue
                meta = {
                    "name": part["name"],
                    "sequence": part["sequence"],
                    "hash": sha(t.encode()),
                }
                hits.extend(meta | r for r in extract(t, x["filed"]))
            docs[a] = {
                "source": src,
                "filed": x["filed"],
                "hits": hits,
                "conditional_dates": checkpoints(hits),
            }
    return {"pin": pin, "cutoff": data["cutoff"], "issuers": out}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("snapshot", type=Path)
    p.add_argument("pin")
    p.add_argument("output", type=Path)
    p.add_argument("roots", nargs="+", type=Path)
    a = p.parse_args()
    blob = encode(run(a.snapshot, a.pin, a.roots))
    with a.output.open("xb") as f:
        f.write(blob)
