"""Evidence-gated historical financing review. No inference of current capacity."""

from datetime import date, timedelta
from decimal import Decimal as D

from transport import check


def amount(n):
    check(type(n) in (str, int), "use decimal strings")
    v = D(n)
    check(v.is_finite() and v >= 0, "amount")
    return v


def facility(
    limit=None, gross=None, reported=None, *, net=None, status="unknown", rounded=False
):
    check(
        status in ("unknown", "suspended", "terminated", "exhausted", "conditional"),
        "status",
    )
    vals = [None if x is None else amount(x) for x in (limit, gross, reported, net)]
    cap, used, left, fees_net = vals
    if used is not None and fees_net is not None:
        check(used >= fees_net, "net exceeds gross")
    calc = None if cap is None or used is None else cap - used
    if calc is not None:
        check(calc >= 0, "capacity conflict")
    if left is not None and calc is not None and not rounded:
        check(calc == left, "unreconciled balance")
    if status == "exhausted":
        check(left in (None, 0) and calc in (None, 0), "exhausted conflict")
        left = D(0)
    return {
        "state": status,
        "limit": limit,
        "gross": gross,
        "net": net,
        "reported": None if left is None else str(left),
        "nominal_estimate": str(calc) if calc is not None and left is None else None,
        "rounded": rounded,
        "current_available": None,
    }


def conversion(principal, ceiling, discount_factor, lows, floor, *, paid=False):
    if paid:
        return {"status": "paid", "shares": 0}
    if floor is None:
        return {"status": "unverified_floor", "shares": None}
    check(
        len(lows) == 3 and all(amount(x) > 0 for x in lows), "three VWAP observations"
    )
    check(
        0 < amount(discount_factor) <= 1 and 0 < amount(floor) <= amount(ceiling),
        "terms",
    )
    price = max(
        amount(floor),
        min(amount(ceiling), amount(discount_factor) * min(map(amount, lows))),
    )
    return {
        "status": "conditional",
        "price": str(price),
        "shares": str(amount(principal) / price),
    }


def put_price(prior, period, *, closed):
    if closed is not True:
        return None
    check(
        len(prior) == 5 and period and all(amount(x) > 0 for x in [*prior, *period]),
        "missing traded prices",
    )
    return str(
        D("0.95")
        * min(sum(sorted(map(amount, prior))[:3]) / 3, min(map(amount, period)))
    )


def closing(issued, already_exercised, underlying, total):
    check(
        all(
            type(x) is int and x >= 0
            for x in [issued, already_exercised, underlying, total]
        ),
        "shares",
    )
    check(
        already_exercised <= issued and issued + underlying == total,
        "closing reconciliation",
    )
    return {
        "issued": issued,
        "included_exercises": already_exercised,
        "other_issued": issued - already_exercised,
        "unexercised_at_close": underlying,
        "total": total,
    }


def restriction(day, days, party):
    check(
        type(days) is int and days > 0 and party in ("issuer", "officers_directors"),
        "scope",
    )
    return {
        "party": party,
        "calendar_checkpoint": None
        if day is None
        else (date.fromisoformat(day) + timedelta(days=days)).isoformat(),
        "unlocked": None,
    }


def supply_state(*, registered, effective, issued, transferable, unrestricted):
    flags = [registered, effective, issued, transferable, unrestricted]
    check(all(x is None or type(x) is bool for x in flags), "tri-state")
    if False in flags:
        return "blocked_on_reviewed_route"
    if None in flags:
        return "unknown"
    return "reviewed_route_only"
