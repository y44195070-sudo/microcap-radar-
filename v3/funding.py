"""Reviewed financing paths. Route scenarios are never cash receipts."""

from datetime import datetime
from fractions import Fraction
from math import ceil

from liquidity import bridge, money
from transport import check
from warrant_lab import positive, show


def route(
    gap,
    kind,
    *,
    gates,
    price,
    shares,
    fee="0",
    sweep="0",
    sweep_cap=None,
    principal_in_gap=None,
):
    required = {
        "active",
        "capacity_checked",
        "restrictions_clear",
        "price_basis",
        "ownership_clear",
    }
    extra = {
        "atm": {"prospectus", "agent"},
        "eloc": {"resale_effective", "prospectus", "notice", "volume", "threshold"},
        "warrant": {"exercisable", "cash_allowed", "holder_election"},
    }
    check(kind in extra and set(gates) == required | extra[kind], "conditions")
    check(all(x is None or type(x) is bool for x in gates.values()), "gate value")
    g = money(gap)
    check(g >= 0, "gap")
    result = {
        "kind": kind,
        "gates": gates,
        "booked": 0,
        "price_target": None,
        "available_now": None,
    }
    if False in gates.values():
        return result | {"status": "blocked"}
    if None in gates.values() or shares is None or price is None:
        return result | {"status": "unverified"}
    check(type(shares) is int and shares >= 0, "share cap")
    p = positive(price)
    f, w = money(fee), money(sweep)
    check(f >= 0 and w >= 0 and f + w < 1, "rates")
    cap = None if sweep_cap is None else money(sweep_cap)
    check(cap is None or cap >= 0, "sweep")
    if w > 0:
        check(
            type(principal_in_gap) is bool and cap is not None,
            "identify principal overlap and cap",
        )
    gross = p * shares
    due = gross * w if cap is None else min(gross * w, cap)
    net = gross * (1 - f) - due
    need = g / (1 - f - w)
    if cap is not None:
        need = min(need, (g + cap) / (1 - f))
    credit = due if principal_in_gap else 0
    if principal_in_gap:
        need = g / (1 - f)
    return result | {
        "status": "scenario",
        "principal_credit": show(credit),
        "gross": show(gross),
        "sweep_paid": show(due),
        "net": show(net),
        "shares_needed": ceil(need / p),
        "gap_after": show(max(Fraction(0), g - net - credit)),
    }


def atm_review(row, filing, hits, cutoff):
    """Consider one unambiguous settled ATM disclosure inside the cash filing."""

    def one(k):
        values = {
            tuple(sorted(h["values"].items()))
            for h in hits
            if h["rule"] == k and h["part"] == 1
        }
        return dict(next(iter(values))) if len(values) == 1 else None

    atm = one("atm_paid")
    debt = one("matching_note")
    if not atm or not debt or not row["history"] or not row["history"]["monthly_burn"]:
        return None

    def number(x):
        return int(x.replace(",", ""))

    def day(x):
        return datetime.strptime(x, "%B %d, %Y").date().isoformat()

    c = row["cash"]
    if (
        c["unit"] != "USD"
        or c["acc"] != filing["acc"]
        or c["end"] != day(atm["anchor"])
        or day(debt["anchor"]) != c["end"]
    ):
        return None
    gross, net, paid, left = [number(atm[k]) for k in ["gross", "net", "paid", "left"]]
    if not (
        gross >= net >= paid > 0
        and number(debt["payment"]) == paid
        and number(debt["principal"]) == left + paid
        and day(debt["maturity"]) > filing["filed"] > c["end"]
    ):
        return None
    src = filing["source"]
    common = {
        "issuer": row["cik"],
        "source": src["url"],
        "unit": "USD",
        "known": src["received"],
    }
    anchor = common | {
        "end": c["end"],
        "cash": c["value"],
        "burn": row["history"]["monthly_burn"],
    }
    events = [
        common
        | {"id": k, "type": k, "amount": v, "settled": True, "through": filing["filed"]}
        for k, v in [("net_funding", net), ("cash_payment", paid)]
    ]
    dues = [
        common
        | {
            "id": "balance",
            "type": "principal_due",
            "amount": left,
            "day": day(debt["maturity"]),
            "confirmed": True,
        }
    ]
    if (
        datetime.fromisoformat(filing["filed"]) - datetime.fromisoformat(c["end"])
    ).days > 180:
        return None
    return {
        "verified_by": filing["filed"],
        "net_increment": net - paid,
        "remaining": left,
        "scenario": bridge(anchor, events, dues, cutoff),
        "manual_identity_check": True,
    }


def installment_review(hits, filed):
    def select(k):
        vs = {tuple(sorted(h["values"].items())) for h in hits if h["rule"] == k}
        return dict(next(iter(vs))) if len(vs) == 1 else None

    terms = select("advanced")
    sched = select("schedule")
    if terms is None or sched is None:
        return None
    amount, face = [int(terms[k].replace(",", "")) for k in ["amount", "face"]]
    per = positive(sched["payment"].replace(",", ""))
    count = int(sched["count"])

    def iso(x):
        return datetime.strptime(x, "%B %d, %Y").date().isoformat()

    if not (
        iso(terms["date"]) <= filed
        and iso(terms["date"]) <= iso(sched["start"]) <= iso(sched["end"])
    ):
        return None
    if per * count != face or amount <= 0:
        return None
    return {
        "advanced": amount,
        "principal": face,
        "premium": face - amount,
        "premium_pct": show(100 * (Fraction(face, amount) - 1)),
        "installments": count,
        "each": show(per),
        "from_day": sched["start"],
        "to_day": sched["end"],
        "net_available": None,
        "paid_to_date": None,
    }


def warrant_receipt(shares, strike, *, cashless, by_note):
    check(
        type(shares) is int
        and shares > 0
        and all(type(x) is bool or x is None for x in (cashless, by_note)),
        "terms",
    )
    return {
        "face_value": show(positive(strike) * shares),
        "strike": str(strike),
        "cashless": cashless,
        "purchase_note": by_note,
        "booked": 0,
        "price_target": None,
    }
