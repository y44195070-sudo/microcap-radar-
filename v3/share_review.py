"""Second pass for issuers without dated candidates. No ranking or live counts."""

import argparse
import json
import re
from datetime import datetime
from pathlib import Path

from capital_review import DATE
from contracts import timestamp
from filing_text import split_submission
from sources import document
from transport import Store, check, encode, now, sha

N = r"([1-9]\d{0,2}(?:,\d{3})+)"
D = "(" + DATE + ")"
PAR = r", par value (?:US)?\$[\d.]+(?: per share)?,"
PAIR = N + " Class A Ordinary Shares and " + N + " Class B Ordinary Shares"
RULES = {
    "common_end": r"\bThe registrant had "
    + N
    + " shares of common stock"
    + PAR
    + " outstanding as of "
    + D,
    "common_start": "As of "
    + D
    + ", there were "
    + N
    + " shares of (?:the registrant.s )?common stock"
    + PAR
    + "(?: of the registrant issued and)? outstanding",
    "common_table": "The number of shares of the registrant.s common stock"
    + PAR
    + " issued and outstanding as of "
    + D
    + ", was "
    + N
    + " shares",
    "approx": "As of "
    + D
    + ", the Company had approximately "
    + N
    + " Ordinary Shares outstanding",
    "dual_start": "As of "
    + D
    + ", "
    + N
    + " of our Class A ordinary shares"
    + PAR
    + " and "
    + N
    + " of our Class B ordinary shares"
    + PAR
    + " were issued and outstanding",
    "dual_end": "Class A Ordinary Shares and Class B Ordinary Shares currently issued and outstanding is "
    + N
    + " and "
    + N
    + " as of "
    + D,
    "annual": "As of the date of this Annual Report, there are "
    + PAIR
    + " outstanding",
    "prospectus": "This is based upon "
    + PAIR
    + " issued and outstanding as of the date of this prospectus",
    "split_approx": "Reverse Stock Split decreased the number of shares of Common Stock issued and outstanding from "
    + N
    + " shares to approximately "
    + N
    + " shares",
    "planned_split": "Reverse Stock Split will reduce the number of outstanding Class A Ordinary Shares of the Company from "
    + N
    + " to approximately "
    + N
    + " Class A Ordinary Shares",
}
PAT = {k: re.compile(v, re.I) for k, v in RULES.items()}


def number(s):
    return int(s.replace(",", ""))


def extract(t, filed):
    seen = set()
    for k, pat in PAT.items():
        for m in pat.finditer(t):
            vals = list(m.groups())
            day = None
            if k not in ("annual", "prospectus", "split_approx", "planned_split"):
                raw = vals.pop(-1 if k in ("common_end", "dual_end") else 0)
                try:
                    day = datetime.strptime(raw, "%B %d, %Y").date().isoformat()
                except ValueError:
                    continue
                if day > filed:
                    continue
            if re.search(
                r"assuming|pro forma|would have|hypothetical",
                t[max(0, m.start() - 75) : m.start()],
                re.I,
            ):
                continue
            key = (k, day, *vals)
            if key in seen:
                continue
            seen.add(key)
            if k in ("split_approx", "planned_split"):
                labels = ["pre_split", "approx_post_split"]
            elif len(vals) == 2:
                labels = ["class_A", "class_B"]
            else:
                labels = ["ordinary" if k == "approx" else "common"]
            yield {
                "rule": k,
                "day": day,
                "counts": dict(zip(labels, map(number, vals), strict=True)),
                "offset": m.start(),
                "text": m[0],
                "approximate": k in ("approx", "split_approx", "planned_split"),
            }


def terms(t):
    m = re.search(
        "There are currently "
        + N
        + r" Series B Warrants outstanding.{0,200}?The "
        + N
        + r" shares included in this prospectus represent our estimate.{0,180}?assumed adjusted exercise price of \$([0-9]+\.\d+)",
        t,
        re.I,
    )
    if m:
        yield {
            "rule": "adjustment_case",
            "offset": m.start(),
            "warrants": number(m[1]),
            "estimated_underlying": number(m[2]),
            "assumed_usd": m[3],
            "text": m[0],
        }
    m = re.search(
        "Up to "
        + N
        + " Units, comprising Up to "
        + N
        + " Class A Ordinary Shares which shall be offered together with underlying Common Warrants which are exercisable into "
        + N
        + " Class A Ordinary Shares",
        t,
        re.I,
    )
    if m:
        bases = {
            x["counts"]["class_A"]
            for x in extract(t, "9999-12-31")
            if x["rule"] == "prospectus"
        }
        if len(bases) != 1:
            return
        base = bases.pop()
        shares, warrants = number(m[2]), number(m[3])
        for value, word in [
            (base + shares, "excluding"),
            (base + shares + warrants, "including"),
        ]:
            if not re.search(
                rf"(?<![0-9,]){value:,} Class A Ordinary Shares and [0-9,]+ Class B Ordinary Shares, {word} the {warrants:,} Class A Ordinary Shares underlying the Common Warrants",
                t,
                re.I,
            ):
                return
        yield {
            "rule": "offering_case",
            "offset": m.start(),
            "text": m[0],
            "pre_A": base,
            "offered_A": shares,
            "underlying_A": warrants,
            "if_sold_A": base + shares,
            "if_sold_exercised_A": base + shares + warrants,
        }


def review(previous, roots, pin):
    content = previous.read_bytes()
    check(sha(content) == pin, "input digest")
    data = json.loads(content)
    cutoff = timestamp(data["cutoff"])
    check(cutoff <= timestamp(now()), "future capture")
    out = {}
    stores = [Store(root) for root in roots]
    for s, v in data["issuers"].items():
        docs = v["documents"]
        if any(
            h["kind"] == "os_candidate" for doc in docs.values() for h in doc["hits"]
        ):
            continue
        result = {
            "observations": [],
            "quarantined": [],
            "current_os": None,
            "float": None,
            "eligible": False,
        }
        out[s] = result
        for a, doc in docs.items():
            source = doc["source"]
            cik = source["url"].split("/data/")[1].split("/")[0].zfill(10)
            key, url = document(cik, a)
            st = next(
                st for st in stores if (st.root / "records" / (key + ".json")).exists()
            )
            b = st.request(key, url)
            check(
                st.used[key] == source
                and timestamp(doc["accepted"])
                <= timestamp(source["received"])
                <= cutoff,
                "evidence mismatch",
            )
            if "quarantine" in doc:
                result["quarantined"].append(a)
                continue
            for part, _, t in split_submission(b, cik, a, doc["form"], ""):
                if not t:
                    continue
                for row in [*extract(t, doc["filed"]), *terms(t)]:
                    result["observations"].append(
                        row
                        | {
                            "acc": a,
                            "filed": doc["filed"],
                            "sequence": part["sequence"],
                            "file": part["name"],
                            "source": source,
                            "text_sha256": sha(t.encode()),
                        }
                    )
    return {"input": pin, "cutoff": data["cutoff"], "issuers": out}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("previous", type=Path)
    p.add_argument("pin")
    p.add_argument("out", type=Path)
    p.add_argument("roots", nargs="+", type=Path)
    args = p.parse_args()
    blob = encode(review(args.previous, args.roots, args.pin))
    with args.out.open("xb") as stream:
        stream.write(blob)
