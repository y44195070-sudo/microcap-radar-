"""Historical cash-only analysis. Never infer current solvency."""

from datetime import date, timedelta
from fractions import Fraction as F

from contracts import timestamp
from transport import check, now
from warrant_lab import positive, show


def money(x):
    check(type(x) in (int, str, float), "amount")
    return F(str(x))


def runway(cash, flow, days, end, asof):
    age = (date.fromisoformat(asof) - date.fromisoformat(end)).days
    check(age >= 0 and type(days) is int and 60 <= days <= 380, "period")
    c = money(cash)
    check(c >= 0, "cash")
    result = {
        "age_days": age,
        "over_120d": age > 120,
        "monthly_burn": None,
        "months": None,
        "band": None,
        "zero_cash_day": None,
    }
    daily = -money(flow) / days
    if daily <= 0:
        return result
    burn = daily * F(487, 16)
    m = c / burn
    n = int(c / daily)
    return result | {
        "monthly_burn": show(burn),
        "months": show(m),
        "band": "under_6" if m < 6 else "6_to_12" if m < 12 else "12_plus",
        "zero_cash_day": (date.fromisoformat(end) + timedelta(days=n)).isoformat()
        if n <= 3653
        else None,
    }


def quarter(cf, items, index):
    end = date.fromisoformat(cf["end"])
    if cf["days"] < 80:
        return None
    if cf["days"] <= 100:
        return cf
    prior = []
    for i, r in enumerate(items):
        a = r["accn"]
        if (
            a not in index
            or r.get("start") != cf["start"]
            or r["filed"] != index[a]["filed"]
            or not r["end"] <= r["filed"] <= cf["filed"]
        ):
            continue
        days = (end - date.fromisoformat(r["end"])).days
        if 80 <= days <= 100 and r["end"] >= cf["start"]:
            prior.append((r["end"], r["filed"], i, r, days))
    if not prior:
        return None
    key = max(x[:2] for x in prior)
    group = [x for x in prior if x[:2] == key]
    if len({(r["accn"], r["val"]) for _, _, _, r, _ in group}) != 1:
        return None
    _, _, i, r, days = group[0]
    return {
        "days": days,
        "end": cf["end"],
        "value": show(money(cf["value"]) - money(r["val"])),
        "prior_acc": r["accn"],
        "prior_end": r["end"],
        "prior_pointer": cf["pointer"][:3] + [i],
        "check_restatements": True,
    }


def bridge(anchor, events, dues, cutoff, months=6):
    """Reviewed net flows only. No hypothetical proceeds or automatic liability deduction."""
    cut = timestamp(cutoff)
    check(
        timestamp(anchor["known"]) <= cut <= timestamp(now())
        and anchor["source"]
        and anchor["issuer"]
        and anchor["unit"],
        "anchor",
    )
    check(type(months) is int and months > 0, "months")
    base = date.fromisoformat(anchor["end"])
    from calendar import monthrange

    year, month = divmod(base.month - 1 + months, 12)
    year += base.year
    month += 1
    horizon = date(year, month, min(base.day, monthrange(year, month)[1]))
    check(base <= timestamp(anchor["known"]).date(), "anchor date")
    cash = money(anchor["cash"])
    check(cash >= 0, "cash")
    burn = positive(anchor["burn"])
    seen = set()
    paid = F(0)
    for e in events + dues:
        check(
            e["id"]
            and e["id"] not in seen
            and e["source"]
            and timestamp(e["known"]) <= cut,
            "event",
        )
        seen.add(e["id"])
        check(all(e[k] == anchor[k] for k in ("issuer", "unit")), "scope")
        if e["type"] == "principal_due":
            check(
                e in dues
                and e["confirmed"] is True
                and base < date.fromisoformat(e["day"]),
                "debt",
            )
            if date.fromisoformat(e["day"]) <= horizon:
                paid += positive(e["amount"])
        else:
            check(
                e in events
                and e["type"] in ("net_funding", "cash_payment")
                and e["settled"] is True
                and date.fromisoformat(e["through"]) <= horizon
                and base
                < date.fromisoformat(e["through"])
                <= timestamp(e["known"]).date(),
                "settled",
            )
            cash += positive(e["amount"]) * (1 if e["type"] == "net_funding" else -1)
    return {
        "cash_before_intervening_burn": show(cash),
        "months": months,
        "horizon": horizon.isoformat(),
        "reviewed_principal": show(paid),
        "scenario_gap": show(max(F(0), months * burn + paid - cash)),
        "current_cash": None,
    }


def warrant_case(gap, shares, strike, *, cash_permitted):
    check(type(shares) is int and shares >= 0 and type(cash_permitted) is bool, "terms")
    p = positive(strike)
    g = money(gap)
    check(g >= 0, "gap")
    gross = shares * p if cash_permitted else F(0)
    return {
        "hypothetical_gross": show(gross),
        "conditional_gap": show(max(F(0), g - gross)),
        "booked": 0,
    }
