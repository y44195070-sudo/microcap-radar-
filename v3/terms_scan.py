"""Rebuild filing evidence, preserving aliases and registration boundaries."""
import json
import re
import sys
from pathlib import Path

from backfill import times
from contracts import timestamp
from filing_text import effect_fields, split_submission
from sources import document
from transport import Store, check, encode, now, sha

RULES = {
    "aggregate_zero_limit": r"in no event shall the aggregate number of .{1,170}?exceed [\d,]+ shares",
    "per_right": r"(?:approximately|up to) [\d,]+ Class A Ordinary Shares for each Warrant exercised without paying",
    "net_formula": r"dividing \[\(A-B\) \(X\)\] by \(A\)",
    "cashless": r"cashless exercise",
    "restricted": r"are restricted securities, are subject to transfer restrictions",
    "pending": r"(?:anticipated|expected) to (?:close|occur) on or about [A-Za-z]+ \d+, \d{4}",
    "receipt": r"closed on [A-Za-z]+ \d+, \d{4}, and the Company received (?:a )?net proceeds of US\$[\d,]+",
    "preserve": r"number of shares issuable .{0,120}?increased such that the aggregate exercise price.{0,160}?shall be equal",
    "reset": r"lowest VWAP during the period commencing five consecutive trading days",
    "adjourned": r"Meeting was adjourned to [A-Za-z]+ \d+, \d{4}",
    "correction": r"incorrectly stated .{1,120}?instead of \$[\d,]+",
    "exercise_lead": r"(?:issued|delivered) [\d,]+ .{0,75}?upon (?:the )?exercise|warrants (?:have been |were )?exercised",
    "placement": r"aggregate of [\d,]+ Class [AB] ordinary shares",
    "underlying": r"exercisable for up to an aggregate of [\d,]+ Class A Ordinary Shares",
}


def matches(t):
    out = {}
    for k, pattern in RULES.items():
        hits = list(re.finditer(pattern, t, re.I))
        if hits:
            out[k] = [list(m.span()) for m in hits]
    nums = {int(t[i:j].split(" Class")[0].split()[-1].replace(",", ""))
            for i, j in out.get("per_right", [])}
    return dict(spans=out, conflicting_per_right=len(nums) > 1)


def observations(t, filed):
    """Extract only explicit cumulative exercise statements in the same paragraph."""
    from datetime import datetime
    dates = re.findall(r"Prospectus supplement dated ([A-Z][a-z]+ \d+, \d{4})", t)
    if len(dates) != 1:
        return []
    def iso(x):
        return datetime.strptime(x, "%B %d, %Y").date().isoformat()
    day = iso(dates[0])
    pattern = (r"On ([A-Z][a-z]+ \d+, \d{4}), the Company entered into a securities "
               r"purchase agreement[^.]{0,180}registered direct offering, which closed on "
               r"([A-Z][a-z]+ \d+, \d{4})\. The Company issued an aggregate of "
               r"([\d,]+) units, each consisting of one Class A ordinary share or one "
               r"pre-funded warrant in lieu thereof, and one warrant,"
               r"(?:(?!Registered Direct Offering|The Company issued).){0,1450}?"
               r"As of the date of this prospectus supplement, ([\d,]+) warrants have "
               r"been exercised, and the pre-funded warrants have been fully exercised\.")
    out = []
    for m in re.finditer(pattern, t):
        start, closed = map(iso, (m[1], m[2]))
        check(start <= closed <= day <= filed, "prospectus dates")
        n, used = [int(x.replace(",", "")) for x in (m[3], m[4])]
        check(0 <= used <= n and n > 0, "exercise count")
        out.append(dict(agreement=start, closed=closed, asof=day, common_original=n,
                        exercised_to_date=used, original_less_exercises=n-used,
                        prefunded_remaining_at_report=0, span=list(m.span())))
    return out


def latest(rows, cutoff):
    """Input is one issuer's observations. Never add successive cumulative reports."""
    history = {}
    for x in sorted(rows, key=lambda v: (v["asof"], v["filed"])):
        if x["filed"] > cutoff:
            continue
        check(x["asof"] <= x["filed"], "future observation")
        key = (x["cik"], x["agreement"], x["closed"])
        old = history.get(key)
        if old:
            check(x["common_original"] == old["common_original"] and
                  x["exercised_to_date"] >= old["exercised_to_date"] and
                  (x["asof"] != old["asof"] or
                   x["exercised_to_date"] == old["exercised_to_date"]), "conflict")
        history[key] = x
    return list(history.values())


def holder(body, c, d):
    from ownership import parse
    from datetime import datetime
    result = parse(body, c, d["form"], d["filed"])
    check(result["status"] == "review", "issuer")
    filers = re.findall(rb"<cik>(\d{10})</cik>", body)
    dates = re.findall(rb"purchased on ([A-Z][a-z]+ \d+, \d{4})", body)
    purchases = [datetime.strptime(x.decode(), "%B %d, %Y").date().isoformat()
                 for x in dates]
    return dict(filer=filers[0].decode() if len(filers) == 1 else None,
                people=result["people"], event=result["event"],
                purchase_dates=purchases, chronology_review=any(
                    p > result["event"] for p in purchases), current_rights=None)


def run(path, pin, root):
    b = Path(path).read_bytes()
    check(sha(b) == pin, "pin")
    cfg = json.loads(b)
    check(timestamp(cfg["cutoff"]) <= timestamp(now()), "future")
    st = Store(root)
    docs, groups, notices = {}, {}, {}
    cumulative = []
    for a, (symbol, c, d) in cfg["rows"].items():
        k, url = document(c, a)
        raw = st.request(k, url)
        check(a == d["acc"] and st.used[k] == d["capture"], "source")
        times(d, st.used[k], cfg["asof"], cfg["cutoff"])
        row = docs[a] = dict(symbol=symbol, cik=c, source=st.used[k],
                             form=d["form"], filed=d["filed"], accepted=d["accepted"],
                             number=d["number"], parts={}, current_sellable=None)
        for part, body, t in split_submission(raw, c, a, d["form"], d["primary"]):
            check(not part["name_conflict"], "primary")
            if part["main"] and d["form"] == "EFFECT":
                note = effect_fields(body, c, d["number"])
                check(note["effective_date"] <= cfg["asof"], "future effectiveness")
                notices.setdefault((c, d["number"]), []).append(a)
                row["notice"] = note
            if part["main"] and d["form"].startswith("SCHEDULE 13G"):
                row["holder"] = holder(body, c, d)
            if part["main"] and d["form"] == "424B5":
                cumulative.extend(v | dict(cik=c, acc=a, filed=d["filed"], current_rights=None)
                                  for v in observations(t, d["filed"]))
            if not t:
                continue
            digest = sha(t.encode())
            seq = str(part["sequence"])
            row["parts"][seq] = dict(url=url.rsplit("/", 1)[0] + "/" + part["name"],
                                     digest=digest, **matches(t))
            if part["main"] and d["form"].startswith("424"):
                groups.setdefault(c + "/" + digest, []).append(a)
    for row in docs.values():
        row["same_file_notices"] = (notices.get((row["cik"], row["number"]), [])
                                     if row["form"].startswith("424") else [])
    return dict(pin=pin, asof=cfg["asof"], cutoff=cfg["cutoff"], docs=docs,
                observations=cumulative, latest=latest(cumulative, cfg["asof"]),
                duplicate_covers=[v for v in groups.values() if len(v) > 1])


if __name__ == "__main__":
    sys.stdout.buffer.write(encode(run(*sys.argv[1:])))
