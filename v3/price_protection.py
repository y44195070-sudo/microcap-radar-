"""Single reviewed PIPE tranche. Explicit authorization and issuance are separate."""

from decimal import Decimal as D

from lot_review import diluted_range, economics
from transport import check


def settlement(
    cash,
    base_shares,
    maximum,
    authorized,
    issued,
    *,
    anchor,
    terms,
    notice,
    filing,
    cutoff,
):
    from contracts import timestamp

    check(
        type(base_shares) is int
        and base_shares > 0
        and all(type(x) is int and x >= 0 for x in (maximum, authorized, issued)),
        "shares",
    )
    check(0 <= issued <= authorized <= maximum, "sequence")
    check(
        terms["basis"] == notice["basis"] == filing["basis"] == anchor["basis"]
        and anchor["basis"],
        "security mismatch",
    )
    check(
        terms["contract"] == notice["contract"] == filing["contract"]
        and terms["contract"],
        "contract mismatch",
    )
    check(anchor["day"] == terms["day"] <= notice["day"] <= filing["day"], "dates")
    for source in [terms, notice, filing]:
        check(
            source["acc"] and timestamp(source["known"]) <= timestamp(cutoff),
            "unavailable evidence",
        )
    check(
        anchor["ordinary"] >= base_shares
        and anchor["span"]["upper"] <= anchor["ordinary"],
        "basis",
    )
    total = base_shares + issued
    cost = D(cash)
    check(cost.is_finite() and cost > 0, "cash")
    return dict(
        initial_cost=str(cost / base_shares),
        adjusted_cost=str(cost / total),
        tranche_shares=total,
        original_cap_vs_historical_float=diluted_range(maximum, anchor["span"]),
        original_cap_vs_historical_os_pct=round(maximum * 100 / anchor["ordinary"], 5),
        unused_adjustment_ceiling=maximum - issued,
        assumption="same tranche, no additional consideration, no split or sale",
        sensitivity=economics(
            total, cost / total, [cost / total * D(x) for x in ("0.5", "1", "2")]
        ),
        current_float=None,
    )
