"""Conditional, single-notice calculations. No automatic inference of live terms."""
import json
import math
import re
import sys
from fractions import Fraction
from pathlib import Path

from contracts import timestamp
from filing_text import split_submission
from float_audit import joint
from sources import document
from supply_bridge import read_doc, extract
from transport import Store, check, sha
from warrant_lab import positive, show


def window(values, n):
    check(type(n) is int and n > 0 and len(values) == n, "incomplete window")
    return [positive(v) for v in values]


def prior_vwaps(records, sessions, notice, basis, length):
    """The calendar must already exclude ineligible sessions under the note."""
    cut = timestamp(notice)
    check(basis and type(length) is int and length > 0, "basis")
    eligible = [timestamp(s) for s in sessions if timestamp(s) < cut]
    check(eligible == sorted(set(eligible)) and len(eligible) >= length, "session order")
    needed = eligible[-length:]
    values = {}
    for r in records:
        close = timestamp(r["close"])
        if close not in needed or timestamp(r["known"]) > cut:
            continue
        check(r["source"] and r["basis"] == basis and close <= timestamp(r["known"])
              and close not in values and r["kind"] == "daily_vwap", "observation")
        values[close] = r["value"]
    check(len(values) == length, "unavailable VWAP")
    return [values[s] for s in needed]


def reset(price, daily, *, length, lowest, session):
    """Caller supplies consecutive qualified post-event VWAPs in one share basis."""
    check(type(session) is int and session == length + 1, "wrong effective session")
    v = window(daily, length)
    check(type(lowest) is int and 1 <= lowest <= length, "lowest count")
    return show(min(positive(price), sum(sorted(v)[:lowest]) / lowest))


def anniversary(floor, closes):
    c = window(closes, 5)
    return show(min(positive(floor), min(c[-1], sum(c) / 5) / 5))


def capacity(os, held, pct):
    check(type(os) is int and type(held) is int and 0 <= held <= os and os > 0, "ownership")
    limit = positive(pct) / 100
    check(limit < 1, "ownership cap")
    return max(0, math.floor((limit * os - held) / (1 - limit)))


def quote(amount, strike, floor, daily, *, rate, method, length, prior_high=None):
    """One optional conversion. Rounded gross shares precede ownership limits."""
    a, c, f = map(positive, (amount, strike, floor))
    r = positive(rate) / 100
    check(r <= 1 and method in ("mean", "low"), "pricing rule")
    v = window(daily, length)
    y = r * (min(v) if method == "low" else sum(v) / length)
    price = min(c, max(f, y))
    gross = math.ceil(a / price)
    cash = None
    binding = y < f and f < c
    if binding and prior_high is not None:
        gap = a / min(c, y) - gross
        if gap >= 0:
            cash = show(max(positive(prior_high), price) * gap)
    return dict(component=show(y), price=show(price), gross=gross,
                strict_floor=binding, boundary_review=(y == f or c == f),
                conditional_cash_before_deferral=cash)


def modes(session, active):
    check(type(session) is int and session >= 0 and
          (active is None or type(active) is bool), "status")
    if not 10 <= session <= 70 or active is False:
        return ["base"]
    return ["waiver"] if active else ["base", "waiver"]


def field(pattern, text):
    values = set(re.findall(pattern, text))
    check(len(values) == 1, "review " + pattern[:35])
    return values.pop()


def verify(t, terms):
    for s in terms:
        check(s in t, "missing " + s[:45])


def audit(config):
    check(config["asof"] == "2026-12-14", "review scope")
    store = Store("rawD3")
    docs = config["docs"]
    cutoff = timestamp(config["cutoff"])
    main, exhibits = {}, {}
    for k, d in docs.items():
        check(d["acc"].endswith("-"+k), "accession")
        main[k] = read_doc(store, dict(d, cik="0001981662"), cutoff, config["asof"])
        if k in ("090519", "122681"):
            raw = store.request(*document("0001981662", d["acc"]))
            for p, _, t in split_submission(raw, "0001981662", d["acc"], d["form"], d["primary"]):
                if not p["name"].endswith(".htm"):
                    continue
                check(not p["name_conflict"] and p["name"] not in exhibits, "exhibit")
                exhibits[p["name"]] = t
    n = exhibits["ea030160101ex10-2.htm"]
    w = exhibits["ea031307301ex10-2.htm"]
    leak = exhibits["ea030160101ex10-3.htm"]
    verify(n, ["Issuance Dates: June 3, 2025 and July 16, 2025", "Exchange Date: August 14, 2026",
               "lower of (i) the applicable Conversion Price", "greater of (x) the Floor Price",
               "sum of the VWAP of the Ordinary Shares for each of the ten (10) Trading Days",
               "immediately preceding the delivery or deemed delivery", "up to the nearest whole share",
               "five (5) Trading Days with the lowest VWAP", "fifteen (15) consecutive Trading Day",
               "sixteenth (16th) Trading Day immediately following", "reduced (but in no event increased)",
               "each six month anniversary", "20% of the lower of (x) the closing price",
               "Conversion Floor Price Deferral", "Alternate Conversion Floor Amount” means an amount in cash",
               "less than 4.5 hours", "suspended from trading during the final hour"])
    verify(w, ["10th Trading Day", "70th Trading Day", "clause (y) of Section 32(g)",
               "seven (7) consecutive Trading Day", "executed and delivered by each",
               "paid the Legal Fee Amount in full", "August 11, 2026"])
    verify(leak, ["$550,000.00", "20% of the quotient", "daily composite trading volume"])
    verify(main["122681"], ["entered into a Limited Waiver and Repurchase Agreement",
                            "Form of Limited Waiver and Repurchase Agreement"])
    verify(main["123926"], ["525,871 Class A", "November 30, 2026"])
    verify(main["127649"], ["Change of Company Name"])
    rate = field(r"Floor Price and \(y\) (\d+)% of the price computed", n)
    low = field(r"(\d+)% of the lowest daily VWAP", w)
    cp = field(r"“Conversion Price” means, as of any Conversion Date or other date of determination, \$([\d.]+),", n)
    fp = field(r"“Floor Price” means \$([\d.]+) ", n)
    pct = field(r"excess of ([\d.]+)% \(the “Maximum Percentage”", n)
    reported, eligible = extract(r"aggregate principal amount of US\$([\d,]+)\. Of this amount, only US\$([\d,]+)", main["121113"])
    before, after = extract(r"immediately prior to the Proposed Offering is \$([\d,]+).{0,152}shall be \$([\d,]+)", w)
    principal, = extract(r"repurchase, \$([\d,]+) of the outstanding principal", w)
    check(before - principal == after and eligible <= reported, "principal bridge")
    later = joint(main["126297"])
    rows = []
    for last in ("1.00", "0.50", "0.25", "0.10", "0.05"):
        values = ["1"]*9 + [last]
        def example(method, size, discount):
            return quote(10000, "1", "0.10", values[-size:], rate=discount,
                         method=method, length=size, prior_high=show(positive(last)*Fraction(11,10)))
        rows.append(dict(last=last, base=example("mean", 10, rate),
                         waiver=example("low", 7, low)))
    return dict(retrospective_only=True, sources=config,
                original_terms=dict(conversion=cp, floor=fp, blocker_pct=pct,
                                    base_mean10_pct=rate, waiver_min7_pct=low),
                amounts=dict(nov17_aggregate=reported, nov17_eligible=eligible,
                             pre_offering_note=before, pro_forma_note=after,
                             unresolved_difference=before-reported),
                class_a_gap=later["class_a"]-extract(r"to approximately ([\d,]+) Class A Ordinary Shares", main["123926"])[0],
                live=dict(strike=None, floor=None, waiver=None, converted=None,
                          available=None, float=None, attributed_gap=None),
                synthetic_only=dict(amount=10000, strike="1", floor="0.10",
                                    first_nine_vwaps="1", prior_high="1.10 times last VWAP", rows=rows))


if __name__ == "__main__":
    data = Path("inputD3.json").read_bytes()
    check(sha(data) == sys.argv[1], "snapshot digest")
    print(json.dumps(audit(json.loads(data)), sort_keys=True, indent=2))
