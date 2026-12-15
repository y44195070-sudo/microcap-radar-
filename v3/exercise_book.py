"""One reviewed issuer, instrument and split basis. Never infer exercise from O/S."""
from fractions import Fraction

from contracts import timestamp
from supply import supply_state
from transport import check, now
from warrant_lab import positive, show


def integer(x, zero=False):
    check(type(x) is int and x >= (0 if zero else 1), "whole units")
    return x


def net_delivery(quantity, strike, reference):
    """Exact unrounded standard net exercise. Not a zero-price multiplier."""
    n = integer(quantity)
    k, p = map(positive, (strike, reference))
    check(p > k, "no positive net delivery")
    return n * (p - k) / p


def replay(anchor, events, cutoff, *, confirmation=None, float_row=None, route=None):
    cut = timestamp(cutoff)
    check(cut <= timestamp(now()), "future")
    keys = ("cik", "lot", "basis", "class")
    seen, evidence = set(), set()

    def validate(x):
        check(all(x[k] and x[k] == anchor[k] for k in keys), "identity")
        when = timestamp(x["effective"])
        check(when <= timestamp(x["known"]) <= cut and x["source"], "time or source")
        return when

    last = validate(anchor)
    remaining = integer(anchor["rights"])
    cap = anchor.get("zero_cap")
    if cap is not None:
        integer(cap)
    zero_delivered = delivered = 0
    history = []
    for e in events:
        when = validate(e)
        check(when > last, "ambiguous sequence")
        last = when
        key = (e["source"], e["locator"])
        check(e["id"] and e["id"] not in seen and e["locator"] and key not in evidence,
              "duplicate")
        seen.add(e["id"])
        evidence.add(key)
        kind = e["kind"]
        check(remaining > 0, "closed lot")
        if kind == "replace":
            check(e["supersedes_all"] is True and e["prior"] == remaining,
                  "replacement scope")
            remaining = integer(e["new_rights"], True)
            cap = e["new_zero_cap"]
            if cap is not None:
                integer(cap)
            zero_delivered = 0
        else:
            used = integer(e["used"])
            issued = integer(e["issued"], True)
            check(used <= remaining, "overdraw")
            if kind == "zero":
                check(cap is not None and e["formula_verified"] is True and
                      0 < issued <= cap - zero_delivered, "zero limit")
                zero_delivered += issued
            elif kind == "net":
                n = net_delivery(used, e["strike"], e["reference"])
                check(n.denominator == 1 and n == issued, "rounding or delivery")
            elif kind == "cash":
                check(used == issued, "one-for-one basis")
            else:
                check(kind == "cancel" and issued == 0, "unsupported")
            delivered += issued
            remaining -= used
        history.append(dict(id=e["id"], rights=remaining, delivered=delivered))

    checked = None
    if confirmation is not None:
        check(validate(confirmation) == cut and confirmation["complete"] is True and
              integer(confirmation["rights"], True) == remaining, "unreconciled")
        checked = remaining
    ratio = None
    if float_row is not None:
        check(checked is not None and validate(float_row) == cut
              and float_row["real_float"] is True, "float basis")
        ratio = show(Fraction(checked, integer(float_row["shares"])))
    state = "unknown"
    if route is not None:
        check(validate(route) == cut, "stale route")
        state = supply_state(**route["flags"])
    return dict(history=history, last_reconstructed_rights=remaining,
                documented_deliveries=delivered, confirmed_rights=checked,
                one_for_one_rights_over_float=ratio, reviewed_route=state,
                current_sellable=None, eligible=False)
