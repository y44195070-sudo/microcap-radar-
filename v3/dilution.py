"""One adjudicated tranche at a time. Exact units, no inferred rights."""

from fractions import Fraction

from contracts import timestamp
from transport import check, now
from warrant_lab import positive, show


def roll(opening, events, cutoff):
    cut = timestamp(cutoff)
    check(cut <= timestamp(now()), "future")
    kind = opening["kind"]
    check(
        kind in ("note", "warrant")
        and opening["lot"]
        and opening["basis"]
        and opening["source"],
        "identity",
    )
    check(timestamp(opening["asof"]) <= timestamp(opening["known"]) <= cut, "anchor")
    basis = opening["basis"]
    seen = {basis}
    price = (
        None
        if kind == "warrant" and opening["price"] is None
        else positive(opening["price"])
    )
    balance = positive(opening["balance"])
    history = []
    ids = set()
    last = timestamp(opening["asof"])
    for e in events:
        t = timestamp(e["effective"])
        check(
            last < t <= cut and timestamp(e["known"]) <= cut and e["source"],
            "time or evidence",
        )
        last = t
        check(
            e["id"]
            and e["id"] not in ids
            and e["lot"] == opening["lot"]
            and e["basis"] == basis,
            "duplicate or wrong lot",
        )
        ids.add(e["id"])
        action = e["action"]
        check(balance > 0, "closed")
        if action == "split":
            n = e["old_per_new"]
            check(
                type(n) is int
                and n > 1
                and e["new_basis"]
                and e["new_basis"] not in seen
                and e["proportional"] is True,
                "split",
            )
            basis = e["new_basis"]
            seen.add(basis)
            if price is not None:
                price *= n
            if kind == "warrant":
                balance /= n
        elif action == "reset":
            check(price is not None, "missing price")
            check(
                e["trigger"] in ("issuance", "combination") and e["confirmed"] is True,
                "unconfirmed",
            )
            check(e["floor"] is not None, "unknown floor")
            p = positive(e["reference"])
            if e["floor"] != "none":
                p = max(p, positive(e["floor"]))
            p = min(price, p)
            check(
                e["rule"] in ("price_only", "preserve_cash")
                and (kind == "warrant" or e["rule"] == "price_only"),
                "reset rule",
            )
            if e["rule"] == "preserve_cash":
                balance *= price / p
            price = p
        elif action in ("exercise", "convert", "cancel", "repay"):
            check(
                action == "cancel"
                or (kind == "note" and action in ("convert", "repay"))
                or (kind == "warrant" and action == "exercise"),
                "unit",
            )
            used = positive(e["used"])
            check(used <= balance, "overdraw")
            if action in ("exercise", "convert"):
                n = e["shares_issued"]
                check(type(n) is int and n >= 0, "delivery")
                if action == "exercise":
                    check(used.denominator == 1 and n <= used, "exercise")
            balance -= used
        else:
            raise ValueError("action")
        history.append(
            {
                "event": e,
                "basis": basis,
                "balance": str(balance),
                "price": show(price) if price is not None else None,
            }
        )
    q = balance if kind == "warrant" else balance / price
    return {
        "anchor": opening,
        "cutoff": cutoff,
        "history": history,
        "basis": basis,
        "remaining": str(balance),
        "price": show(price) if price is not None else None,
        "theoretical_shares": str(q),
        "saleable_now": None,
    }


def compare(old, new, n):
    check(
        type(n) is int
        and n > 1
        and old
        and len(old) == len(new)
        and all(type(x) is int and x >= 0 for x in [*old, *new]),
        "components",
    )
    return {
        "old_per_new": n,
        "exact_total": str(Fraction(sum(old), n)),
        "reported": sum(new),
        "matches_component_floor": [x // n for x in old] == new,
    }
