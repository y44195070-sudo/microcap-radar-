"""Offline, retrospective audit. The manifest pins reviewed sections, not live signals."""
import json
import re
import sys
from datetime import datetime, UTC
from pathlib import Path

from contracts import timestamp
from filing_text import split_submission, visible
from lot_review import lots
from ownership import bounds, parse
from sources import document
from transport import Store, check, sha


def count(s):
    return int(s.replace(",", ""))


def envelope(total, basis, day, evidence):
    return bounds(total, [
        dict(lot=lot, shares=n, source=source, state="restricted",
             basis=kind, asof=when, disjoint=True)
        for lot, n, source, kind, when in evidence
    ], basis=basis, asof=day)


def direct(rows, total):
    owners = {}
    for name, n in rows:
        key = " ".join(name.casefold().split())
        check(key and type(n) is int and n > 0 and owners.setdefault(key, n) == n,
              "ambiguous direct ownership")
    check(sum(owners.values()) == total, "class not reconciled")
    return list(owners.values())


def joint(t):
    totals = re.findall(
        r"based on ([\d,]+) Class A ordinary shares and ([\d,]+) Class B ordinary shares issued and outstanding as of (December 3, 2026)", t)
    check(len(totals) == 2 and len(set(totals)) == 1, "denominator conflict")
    a, b, _ = totals[0]
    pairs = re.findall(
        r"Consists of ([\d,]+) Class B ordinary shares held by (.{1,60}?) and ([\d,]+) Class B ordinary shares held by .{1,40}?spouse, (.{1,60}?), as of December 3, 2026", t)
    check(len(pairs) == 2 and len(set(pairs)) == 1, "joint disclosures")
    rows = [(name, count(n)) for p in pairs for n, name in (p[:2], p[2:])]
    return dict(day="2026-12-03", class_a=count(a), class_b=count(b),
                direct_b=direct(rows, count(b)), subtract_from_a=0)


def closing(annual, schedule, src, other):
    sponsor = lots(annual, src)
    check(sponsor and sponsor["asof"] == "2026-10-01", "closing date")
    issued = set(re.findall(
        r"simultaneously with the Closing, issuing an aggregate of ([\d,]+) Pubco Ordinary Shares to SEALSQ", annual, re.I))
    m = re.search(
        r"directly holds ([\d,]+) WISeSat Ordinary Shares \(consisting of ([\d,]+) Ordinary Shares received in the Share Exchange, ([\d,]+) Ordinary Shares received in the PIPE Investment and ([\d,]+) Ordinary Shares received in the SpaceAIQ note conversion", schedule)
    check(m and issued == {m[3]}, "PIPE mismatch")
    total, exchange, pipe, note = map(count, m.groups())
    check(total == exchange + pipe + note, "direct shares")
    check('to SEALSQ under the Subscription Agreement (the "PIPE Registrable Shares") are subject to a lock-up from the Closing until 60 days after' in schedule
          and "is declared effective by the SEC. The lock-up is subject to early release" in schedule, "restriction")
    cap = re.search(r"SEALSQ may also be entitled to receive up to ([\d,]+) Additional Subscription Shares if", schedule)
    check(cap, "conditional")
    basis, day = src + "/ordinary", sponsor["asof"]
    span = envelope(sponsor["ordinary"], basis, day, [
        ("sponsor", sponsor["restricted"], src, basis, day),
        ("PIPE", pipe, other, basis, day)])
    return dict(day=day, ordinary=sponsor["ordinary"], sponsor=sponsor["restricted"],
                pipe=pipe, prior=sponsor["span"], span=span, unlock=None,
                conditional_max=count(cap[1]), conditional_over_upper_pct=round(
                    100 * count(cap[1]) / span["upper"], 4) if span["upper"] else None)


def factor(token):
    words = {"one-for-ten": 10, "one-for-fifty": 50, "six to one share consolidation": 6,
             "one (1) share for four (4)": 4, "one (1) share for eight (8)": 8,
             "one (1) share for one hundred (100)": 100}
    if token in words:
        return words[token]
    m = re.fullmatch(r"(\d+)-(?:to|for)-(\d+)", token)
    check(m and min(map(int, m.groups())) == 1, "ratio")
    return max(map(int, m.groups()))


def estimates(t, ratio):
    matches = re.findall(
        r"outstanding(?: Class A Ordinary Shares of the Company)? from (?:approximately )?([\d,]+)(?: shares)? to approximately ([\d,]+)", t)
    matches += re.findall(
        r"there were ([\d,]+) shares of common stock outstanding\. As a result of the Reverse Split, there will be approximately ([\d,]+)", t)
    if not matches:
        return None
    check(len(set(matches)) == 1, "multiple counts")
    pre, after = map(count, matches[0])
    return dict(pre_reference=pre, post_approx=after,
                within_one_share=abs(pre - after * ratio) <= ratio)


def run(config):
    store = Store("rawD")
    cutoff = timestamp(config["cutoff"])
    docs, market = config["docs"], config["market"]
    texts = {}
    for k, d in docs.items():
        c, a = d["cik"], d["acc"]
        key, url = document(c, a)
        raw = store.request(key, url)
        check(market[d["symbol"]]["cik"] == c and store.used[key] == d["meta"]
              and timestamp(d["accepted"]) <= timestamp(d["meta"]["received"]) <= cutoff
              and d["filed"] <= config["asof"], "source")
        parts = split_submission(raw, c, a, d["form"], d["primary"])
        [(p, b, t)] = [x for x in parts if int(x[0]["sequence"]) == d["sequence"]]
        check(not p["name_conflict"], "part")
        if d["form"].startswith("SCHEDULE"):
            parse(b, c, d["form"], d["filed"])
            t = visible(b)
        texts[k] = t
    actions, used = [], set()
    for s, feed in market.items():
        check(re.fullmatch("[A-Z]+", s), "ticker")
        raw = Path("prices8", s+"0").read_bytes()
        check(sha(raw) == feed["sha256"] and timestamp(feed["received"]) <= cutoff, "feed")
        result = json.loads(raw)["chart"]["result"][0]
        check(result["meta"]["symbol"] == s, "identity")
        for e in result.get("events", {}).get("splits", {}).values():
            date = datetime.fromtimestamp(e["date"], UTC).date()
            day = date.isoformat()
            if not config["start"] <= day <= config["asof"]:
                continue
            ratio = e["denominator"]
            check(e["numerator"] == 1 and ratio > 1 and int(ratio) == ratio, "reverse split")
            row = dict(symbol=s, day=day, ratio=int(ratio), disclosure=None)
            for k, d in docs.items():
                token = d["token"]
                if d["symbol"] != s or not token or factor(token) != ratio:
                    continue
                t = texts[k]
                if date.strftime("%B %-d, %Y") in t and token in t.lower():
                    check(k not in used and not row["disclosure"], "ambiguous match")
                    used.add(k)
                    row.update(disclosure=k, counts=estimates(t, int(ratio)))
            actions.append(row)
    check(used == {k for k, d in docs.items() if d["token"]}, "unmatched reviewed evidence")
    n = joint(texts["126297"])
    [last] = [x for x in actions if x["disclosure"] == "123926"]
    check(last["day"] < n["day"] and f"{last['counts']['post_approx']:,} Class A Ordinary Shares" in texts["123926"], "basis")
    n.update(gap_vs_estimate=n["class_a"]-last["counts"]["post_approx"], cause=None)
    h = closing(texts["107579"], texts["108089"], docs["107579"]["acc"], docs["108089"]["acc"])
    for case, refs, issuer in [(n, ["123926","126297"], "0001981662"),
                               (h, ["107579","108089"], "0002101411")]:
        check(all(docs[k]["cik"] == issuer for k in refs), "case identity")
        case.update(refs=refs, latest_acceptance=max(docs[k]["accepted"] for k in refs))
    return dict(retrospective_only=True, current_float={s: None for s in market},
                actions=sorted(actions, key=lambda x:(x["day"],x["symbol"])),
                matched=len(used), NIVF=n, SAIQ=h, sources=config)


if __name__ == "__main__":
    raw = Path(sys.argv[1]).read_bytes()
    check(sha(raw) == sys.argv[2], "manifest hash")
    print(json.dumps(run(json.loads(raw)), sort_keys=True, indent=2))
