"""Scoped textual evidence for resets. Multiple event mechanisms may coexist."""

import json
import re
import sys
from pathlib import Path

from contracts import timestamp
from filing_text import split_submission
from sources import document
from transport import Store, check, encode, now, sha
from warrant_lab import positive, show

RULES = {
    "scheduled_fixed_quantity": r"six \(6\) months thereafter.{0,200}?lowest Closing Price of the Common Stock during the twenty \(20\).{0,250}?shall not increase or otherwise change the number of Warrant Shares",
    "scheduled_preserve_cash": r"six \(6\) months thereafter.{0,200}?lowest VWAP of the Common Stock during the twenty \(20\).{0,270}?shall simultaneously be increased.{0,175}?equals the aggregate Exercise Price",
    "acquisition_risk": r"dilutive issuances of equity securities.{0,105}?(?:acquisition|incurrence of debt|unknown liabilities)",
    "voting_threshold": r"dilutive issuances of Class A Ordinary Shares.{0,120}?20%",
    "plan_pool": r"full ratchet anti-dilution provision to ensure that the award pool",
    "definition_only": r"full ratchet. or .weighted average. anti-dilution provisions",
    "issuance_quantity_unchanged": r"number of Class A ordinary shares issuable pursuant to the (?:Common|Ordinary) Warrant will remain the same as prior to the Dilutive Issuance",
    "combination_preserve_cash": r"VWAP reported after adjusting for the Share Combination Event.{0,230}?aggregate exercise price.{0,110}?equal to the aggregate exercise price on the issuance date",
    "issuance_window": r"lowest VWAP during the period commencing five consecutive Trading Days.{0,125}?(?P<anchor>consummation of such issuance|public disclosure of the Subsequent Equity Sale)",
    "section_preserve_cash": r"Simultaneously with any adjustment to the Exercise Price pursuant to this Section 2,.{0,300}?same as the aggregate Exercise Price",
    "exclusion": r"shall not apply to an Exempt Issuance|excluded from these dilutive issuance provisions|excluding any Excluded Securities",
    "issuance_price_link": r"(?:Exercise|Conversion) Price then in effect shall be reduced to an amount equal to the New Issuance Price|exercise price of such SPA Warrant will be reduced to equal the Base Share Price",
    "full_ratchet_threshold": r"full ratchet anti-dilution price protection upon issuance.{0,110}?below \$(?P<threshold>[\d.]+) per share",
    "floor_reference": r"floor price of \$(?P<floor>\d+\.\d+)\b",
    "floor_removed_report": r"On (?P<day>[A-Z][a-z]+ \d+, \d{4}), pursuant to a further amendment.{0,260}?were removed from the First .{1,12} Note and the Second .{1,12} Note",
    "preferred_ratchet_report": r"As a result of the pricing of the (?P<funding>[^,]{1,80}), under the anti-dilution and ratchet adjustment provisions.{0,200}?conversion price of the preferred shares previously issued pursuant to the SPA was adjusted to \$(?P<price>\d+\.\d+)",
    "downround_report": r"Upon the closing of the private placement in (?P<month>[A-Za-z]+ \d{4}).{0,80}?down round feature of the Preferred Shares was triggered, and their conversion price was reduced to the floor price of \$(?P<price>\d+\.\d+)",
    "reset_report": r"On (?P<day>[A-Za-z]+ \d+, \d{4}), the conversion price(?: of the Series A Preferred)? was adjusted to \$(?P<price>\d+\.\d+) per share pursuant to the reset provisions",
    "pre_split_terms": r"immediately prior to the effectiveness of the Share Consolidation, the Company had ordinary warrants to purchase up to (?P<shares>[\d,]+) Class A Ordinary Shares, with an initial exercise price of US\$(?P<price>\d+\.\d+) per share, issued on (?P<issue>[A-Za-z]+ \d+, \d{4})",
    "interim_report": r"As of (?P<day>[A-Za-z]+ \d+, \d{4}), the exercise price was adjusted to US\$(?P<price>\d+\.\d+) per share and the number of warrant shares was adjusted to approximately (?P<shares>[\d,]+) Class A",
    "split_terms": r"on (?P<day>[A-Za-z]+ \d+, \d{4}), .{1,120}?effected a (?P<ratio>\d+)-for-1 share consolidation.{0,210}?ordinary warrants issued by the Company on (?P<issue>[A-Za-z]+ \d+, \d{4})",
    "combination_report": r"Share Combination Adjustment Period ended at the close of trading on (?P<end>[A-Za-z]+ \d+, \d{4})\. The Event Market Price is US\$(?P<price>\d+\.\d+),.{1,170}?exercise price of the Ordinary Warrants has been adjusted accordingly\..{0,190}?Company issued (?P<issued>[\d,]+) Class A ordinary shares\..{0,140}?outstanding Ordinary Warrants to purchase up to approximately (?P<remaining>\d[\d,]*)",
}
RX = {k: re.compile(p, re.IGNORECASE) for k, p in RULES.items()}


def extract(text):
    for k, p in RX.items():
        for m in p.finditer(text):
            yield {
                "rule": k,
                "values": m.groupdict(),
                "offset": m.start(),
                "end": m.end(),
                "context": text[max(0, m.start() - 90) : m.end() + 90],
            }


def reconcile(start, ratio, final, issued, reported):
    """Counterfactual only. Issuance-date price applied to original units."""
    check(
        all(type(n) is int for n in (ratio, issued, reported))
        and ratio > 1
        and min(issued, reported) >= 0,
        "counts",
    )
    q = positive(start["shares"])
    p = positive(start["price"])
    k = positive(final)
    check(k <= p * ratio, "not a reduction")
    model = q * p / k - issued
    check(model >= 0, "negative scenario")
    return {
        "proportional_shares": show(q / ratio),
        "proportional_price": show(p * ratio),
        "scenario_remaining": show(model),
        "reported_approx": reported,
        "scenario_minus_reported": show(model - reported),
        "reported_over_proportional": show(reported * ratio / q),
        "current_remaining": None,
    }


def linked_review(evidence):
    """Join narrow ordinary warrant reports only within one issuer."""

    def collect(rule):
        return [
            (acc, h["values"])
            for acc, d in evidence.items()
            for h in d["hits"]
            if h["part"] == 1 and h["rule"] == rule
        ]

    def number(x):
        return int(x.replace(",", ""))

    def date(s):
        from datetime import datetime

        return datetime.strptime(s, "%B %d, %Y").date().isoformat()

    answers = []
    for acc, last in collect("combination_report"):
        terms = [v for a, v in collect("split_terms") if a == acc]
        if len(terms) != 1:
            continue
        t = terms[0]
        starts = [
            (a, v)
            for a, v in collect("pre_split_terms")
            if v["issue"] == t["issue"]
            and evidence[a]["filed"] <= evidence[acc]["filed"]
        ]
        if len(starts) != 1:
            continue
        a, v = starts[0]
        if not (
            date(v["issue"])
            < date(t["day"])
            <= evidence[a]["filed"]
            <= date(last["end"])
            <= evidence[acc]["filed"]
        ):
            continue
        values = reconcile(
            {"price": v["price"], "shares": number(v["shares"])},
            int(t["ratio"]),
            last["price"],
            number(last["issued"]),
            number(last["remaining"]),
        )
        answers.append(
            dict(
                start=a,
                final=acc,
                issue=t["issue"],
                reported_asof=evidence[acc]["filed"],
                review_required=True,
                **values,
            )
        )
    return answers


def run(paths, pin, roots):
    blobs = [Path(p).read_bytes() for p in paths]
    check(sha(encode([sha(b) for b in blobs])) == pin, "input")
    cap, prev = map(json.loads, blobs)
    cut = timestamp(cap["cutoff"])
    check(
        cut <= timestamp(now())
        and cap["cutoff"] == prev["cutoff"]
        and cap["asof"] == prev["asof"],
        "snapshot",
    )
    stores = [Store(Path(p)) for p in roots]
    out = {}
    for s, v in prev["issuers"].items():
        seeds = {
            (a, h["part"], h["text_hash"], h["offset"])
            for a, d in v["evidence"].items()
            for h in d["hits"]
            if h.get("rule") == "issuance_reset"
        }
        if not seeds:
            continue
        result = out[s] = {
            "evidence": {},
            "scanned": 0,
            "confirmed_current": None,
            "eligible": False,
        }
        for acc, x in cap["issuers"][s]["documents"].items():
            if "quarantine" in x:
                continue
            src = x["source"]
            cik = src["url"].split("/data/")[1].split("/")[0].zfill(10)
            key, url = document(cik, acc)
            st = next(
                y for y in stores if (y.root / "records" / (key + ".json")).exists()
            )
            raw = st.request(key, url)
            check(
                st.used[key] == src
                and timestamp(x["accepted"]) <= timestamp(src["received"]) <= cut,
                "source",
            )
            result["scanned"] += 1
            hits = []
            for part, _, t in split_submission(raw, cik, acc, x["form"], ""):
                if not t:
                    continue
                meta = {
                    "part": part["sequence"],
                    "name": part["name"],
                    "text_hash": sha(t.encode()),
                }
                for z in list(seeds):
                    if z[:3] == (acc, meta["part"], meta["text_hash"]):
                        i = z[3]
                        check(
                            re.match(
                                r"dilutive issuance|base share price|full ratchet",
                                t[i:],
                                re.IGNORECASE,
                            ),
                            "seed",
                        )
                        hits.append(
                            dict(
                                **meta,
                                rule="seed",
                                offset=i,
                                context=t[max(0, i - 150) : i + 260],
                            )
                        )
                        seeds.remove(z)
                hits.extend(meta | h for h in extract(t))
            if hits:
                result["evidence"][acc] = {
                    "source": src,
                    "filed": x["filed"],
                    "form": x["form"],
                    "hits": hits,
                }
        check(not seeds, "missing seed")
        result["linked_review"] = linked_review(result["evidence"])
    return {"pin": pin, "cutoff": cap["cutoff"], "asof": cap["asof"], "issuers": out}


if __name__ == "__main__":
    result = run(sys.argv[1:3], sys.argv[3], sys.argv[5:])
    with open(sys.argv[4], "xb") as f:
        f.write(encode(result))
