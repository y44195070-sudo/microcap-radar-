"""Historical, single-issuer, single-class arithmetic. No trading signals."""

from datetime import date
from decimal import Decimal

from transport import check


def count(n):
    check(type(n) is int and n >= 0, "invalid shares")
    return n


def roll(anchor, events):
    state = dict(anchor)
    count(state["shares"])
    date.fromisoformat(state["day"])
    history = [dict(state)]
    seen = set()
    for e in events:
        check(e["id"] and e["id"] not in seen, "duplicate event")
        seen.add(e["id"])
        check(
            e["security"] == state["security"] and e["cik"] == state["cik"],
            "mixed securities",
        )
        check(
            date.fromisoformat(e["day"]) >= date.fromisoformat(state["day"]),
            "event order",
        )
        k = e["kind"]
        if k == "split":
            check(count(e["old"]) > count(e["new"]) > 0, "reverse ratio")
            check(e["basis"] != state["basis"], "duplicate basis")
            state.update(shares=None, basis=e["basis"])
        else:
            check(e["basis"] == state["basis"], "split basis")
            if k == "observed":
                state["shares"] = count(e["shares"])
            elif k in ("issued", "retired"):
                check(state["shares"] is not None, "post-split observation needed")
                state["shares"] = count(
                    state["shares"] + (1 if k == "issued" else -1) * count(e["shares"])
                )
            else:
                check(
                    k
                    in (
                        "registered",
                        "resale",
                        "proposed",
                        "effective",
                        "warrant_granted",
                        "split_proposed",
                    ),
                    "unsupported event",
                )
        state.update(day=e["day"], event=e["id"])
        history.append(dict(state))
    return history


def float_bounds(total, blocks, *, complete=False):
    """Confirmed non-tradable lots only. Overlap must use shared lot IDs."""
    lots = {}
    for name, n in blocks:
        check(name and lots.setdefault(name, count(n)) == n, "lot conflict")
    upper = count(count(total) - sum(lots.values()))
    return {"upper": upper, "estimate": upper if complete is True else None}


def capacity(limit, transactions, *, complete=False):
    """One contract version, one currency. Deduplicate economic draws."""

    def money(x):
        check(type(x) is str, "use decimal strings")
        d = Decimal(x)
        check(d.is_finite() and d >= 0, "invalid amount")
        return d

    draws = {}
    for key, val in transactions:
        d = money(val)
        check(key and draws.setdefault(key, d) == d, "draw conflict")
    left = money(limit) - sum(draws.values())
    check(left >= 0, "overdrawn")
    return str(left) if complete is True else None


def scenario(issued, instruments):
    check(count(issued) > 0, "missing denominator")
    ids = set()
    extra = 0
    for key, qty in instruments:
        check(key and key not in ids, "duplicate tranche")
        ids.add(key)
        extra += count(qty)
    return {
        "increment": extra,
        "if_all_exercised": issued + extra,
        "over_os_pct": round(extra * 100 / issued, 4),
        "post_share_pct": round(extra * 100 / (issued + extra), 4),
    }
