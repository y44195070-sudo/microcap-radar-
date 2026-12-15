"""Offline financing review. Mentions cannot populate the reviewed ledger."""
import json
import re
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

from backfill import locate, times
from contracts import timestamp
from filing_text import split_submission
from sources import document
from supply import supply_state
from transport import Store, check, encode, now, sha

CUES = {
    "agreement": r"\bentered into (?:a |an |the |three )?[^.;]{0,65}?agreement",
    "closing": r"\b(?:closed on|closing (?:occurred|took place)|completed the offering)\b",
    "receipt": r"\breceived (?:aggregate |approximately |the )?(?:net |gross )?proceeds\b",
    "issuance": r"\b(?:company|we) (?:has |have )?issued \d",
    "unregistered": r"\bhave not been registered under\b",
    "resale": r"\b(?:resale|resell|selling shareholders?)\b",
    "conditional": r"\b(?:expected to close|subject to closing|if exercised)\b",
    "fractional": r"\bfractional (?:shares|entitlements)\b",
}


def cues(t):
    return {k: list(m.span()) for k, pattern in CUES.items()
            if (m := re.search(pattern, t, re.I))}


def unique(t, phrase):
    check(bool(phrase) and t.count(phrase) == 1, "missing or ambiguous evidence")
    i = t.index(phrase)
    return [i, i + len(phrase)]


def amount(token, factor):
    check(re.fullmatch(r"(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?", token),
          "numeric token")
    check(type(factor) is int and factor in (1, 1000000), "scale")
    v = Decimal(token.replace(",", "")) * factor
    check(0 < v < 10**18 and v == int(v), "integer amount")
    return int(v)


def evaluate(t, spec, filed):
    # Specs are analyst decisions, separately pinned. Offsets refer to visible text.
    offsets, values = {}, {}
    stages = spec["clauses"]
    check(set(stages) <= {"agreement", "close", "issue", "receipt", "net",
                          "unregistered", "zero_option", "reg_s", "gross", "context"}
          and "agreement" in stages, "stage")
    for k, phrase in stages.items():
        offsets[k] = unique(t, phrase)
    check(re.search(r"^On .{1,150} entered into (?:a |three )", stages["agreement"])
          and "agreement" in stages["agreement"], "contract wording")
    if "close" in stages:
        check(re.search(r"\bclosed on [A-Z][a-z]+ \d|^The closing of the Private Placement occurred",
                        stages["close"]), "closing wording")
    if "issue" in stages:
        check(re.search(r"the Company issued \d|^The Class A Ordinary Shares issued pursuant",
                        stages["issue"]), "issuance wording")
    if "reg_s" in stages:
        check("in reliance on Regulation S" in stages["reg_s"], "exemption wording")
    if "net" in stages:
        check("net proceeds were approximately $" in stages["net"], "reported net")
    if "zero_option" in stages:
        check("zero exercise price option" in stages["zero_option"] and "in no event" in stages["zero_option"] and "exceed" in stages["zero_option"],
              "option limit")
    for k, (stage, token, scale) in spec["numbers"].items():
        expected = {"net_usd": "net", "received_usd": "receipt", "gross_usd": "gross",
                    "ordinary": "issue", "common_units": "issue", "prefunded": "issue",
                    "warrants": "issue", "zero_option_cap": "zero_option",
                    "contract_shares": "gross", "units": "issue"}
        check(expected.get(k) == stage and stage in stages, "amount role")
        check(scale == 1 or k.endswith("_usd"), "share scale")
        unit = " million" if scale == 1000000 else ""
        prefix = r"\$" if k.endswith("_usd") else r"(?<![\d,.$])"
        target = stages[stage].split("net proceeds were approximately ")[-1] if stage == "net" else stages[stage]
        m = re.search(prefix + re.escape(token + unit) + r"(?!\d|[.,]\d)", target)
        check(m and (scale != 1 or not target[m.end():].startswith(" million")),
              "amount evidence")
        values[k] = amount(token, scale)
    if "units" in values:
        check(values["units"] == values["common_units"] + values["prefunded"], "units")
    if "received_usd" in values:
        check(re.search(r"^The Company received net proceeds of \$", stages["receipt"]),
              "receipt wording")
    if "unregistered" in stages:
        check("have not been registered under" in stages["unregistered"], "registration")
    days = spec["dates"]
    check(set(days) <= {"agreement", "close"} and set(days) <= set(stages), "dates")
    check("agreement" in days, "agreement date")
    day = date.fromisoformat(days["agreement"])
    if "three securities purchase agreements" in stages["agreement"]:
        series = r"([A-Z][a-z]+) (\d+), (\d+), and (\d+), (\d{4})"
        m = re.match("On " + series, stages["agreement"])
        z = re.search("closed on " + series + ", respectively", stages.get("close", ""))
        check(m and z and "close" in days, "series")
        order = [int(m[i]) for i in (2, 3, 4)]
        check(len(set(order)) == 3 and day.day in order and
              (m[1], m[5]) == (day.strftime("%B"), str(day.year)), "agreement series")
        end = date.fromisoformat(days["close"])
        check((z[1], int(z[2 + order.index(day.day)]), int(z[5])) ==
              (end.strftime("%B"), end.day, end.year), "closing series")
        if "net" in stages:
            check(stages["net"].startswith(f"The gross proceeds from the {m[1]} {day.day} Offering "),
                  "proceeds mismatch")
        if "issue" in stages:
            check(stages["issue"].startswith(f"In the {m[1]} {day.day} Offering,"),
                  "lot mismatch")
    else:
        for k, v in days.items():
            d = date.fromisoformat(v)
            check(f"{d.strftime('%B')} {d.day}, {d.year}" in stages[k], "event date")
    timeline = [date.fromisoformat(days[k]) for k in ("agreement", "close") if k in days]
    check(timeline == sorted(timeline) and all(d <= date.fromisoformat(filed)
                                               for d in timeline), "chronology")
    route = supply_state(registered=False if "unregistered" in stages else None,
                         effective=None, issued=True if "issue" in stages else None,
                         transferable=None, unrestricted=None)
    return dict(dates=days, kind=spec["kind"], evidence=offsets, amounts=values,
                close_reported=True if "close" in stages else None,
                issuance_reported=True if "issue" in stages else None,
                receipt_reported=True if "received_usd" in values else None,
                approximate_net="net" in stages and "approximately" in stages["net"],
                registered_route_at_filing=route, current_resale=None,
                current_cash=None, eligible=False)


def run(report_path, review_path, pin, root):
    files = [Path(p).read_bytes() for p in (report_path, review_path)]
    check(sha(encode([sha(b) for b in files])) == pin, "pin")
    report, review = map(json.loads, files)
    check(timestamp(report["cutoff"]) <= timestamp(now()), "cutoff")
    st = Store(root)
    rows, ledger, excluded = {}, {}, {}
    seen = set()
    for a, r in report["rows"].items():
        if r["queue"] != "missing_later":
            continue
        record = rows[a] = {k: r[k] for k in ("symbol", "cik", "filed", "accepted",
                                              "form", "source", "status")}
        if r["status"] != "parsed":
            continue
        c = r["cik"]
        key, url = locate(st, c, a)
        raw = st.request(key, url)
        check(st.used[key] == r["source"], "capture")
        times(r, r["source"], report["asof"], report["cutoff"])
        parts = record["parts"] = {}
        for part, _, t in split_submission(raw, c, a, r["form"], ""):
            if not t:
                continue
            seq = str(part["sequence"])
            digest = sha(t.encode())
            check(any(x["part"] == part and x["text_sha256"] == digest
                      for x in r["parts"]), "exhibit identity")
            parts[seq] = dict(name=part["name"], text_sha256=digest, cues=cues(t),
                              url=document(c, a)[1].rsplit("/", 1)[0] + "/" + part["name"])
            choice = review.get(a)
            if not choice or seq != choice["seq"]:
                continue
            check(choice["cik"] == c and choice["hash"] == digest, "review identity")
            if "exclude" in choice:
                check(not choice.get("deals"), "conflicting disposition")
                excluded[a] = dict(seq=seq, span=unique(t, choice["exclude"]))
                continue
            for spec in choice["deals"]:
                deal = c + "/" + spec["id"]
                check(deal not in ledger and spec["id"], "duplicate deal")
                identity = (c, spec["kind"], spec["dates"]["agreement"],
                            spec["clauses"]["agreement"])
                check(identity not in seen, "duplicate evidence")
                seen.add(identity)
                ledger[deal] = evaluate(t, spec, r["filed"]) | dict(acc=a, seq=seq)
        check(len(parts) == len(r["parts"]), "missing part")
    check(set(review) == set(excluded) | {v["acc"] for v in ledger.values()},
          "unresolved review")
    return dict(pin=pin, asof=report["asof"], cutoff=report["cutoff"],
                rows=rows, ledger=ledger, excluded=excluded)


if __name__ == "__main__":
    sys.stdout.buffer.write(encode(run(*sys.argv[1:])))
