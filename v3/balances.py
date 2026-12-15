"""Dated contract observations. No summing across filings or security classes."""

import re

from supply import facility


def observe(t):
    for name, pattern in {
        "preferred_atm": r"As of ([A-Za-z]+ \d+, \d{4}), we have sold an aggregate of ([\d,]+) shares of our (Series [A-Z] Preferred Stock) pursuant to the ATM Sales Agreement for gross proceeds of \$([\d,]+\.\d+). Therefore, as of the date of this Supplement, we may sell shares of our (Series [A-Z] Preferred Stock) for aggregate gross proceeds of \$([\d,]+\.\d+)",
        "common_net": r"Through ([A-Za-z]+ \d+, \d{4}), the Company sold ([\d,]+) shares of its common stock under the ATM Offering and received \$([\d,]+) in net proceeds",
        "common_suspended": r"On ([A-Za-z]+ \d+, \d{4}), the Company announced that it had suspended the at-the-market offering of its Class A common stock under the (\d{4} ATM Agreement). From the inception of the \2 through its suspension, the Company sold an aggregate of approximately [\d.]+ million shares of Class A common stock for gross proceeds of approximately \$([\d.]+) million",
        "subscription": r"As of ([A-Za-z]+ \d+, \d{4}), the Company had approximately \$([\d,]+) of remaining capacity under its Equity Subscription Agreement.{0,130}subject to the filing and effectiveness of a registration statement",
    }.items():
        m = re.search(pattern, t, re.I)
        if not m:
            continue
        row = {
            "kind": name,
            "offset": m.start(),
            "context": m[0],
            "reference_date": m[1],
        }
        if name == "preferred_atm":
            if m[3] != m[5]:
                continue
            row.update(
                security=m[3],
                sold=int(m[2].replace(",", "")),
                balance_date="supplement date",
                **facility(gross=m[4].replace(",", ""), reported=m[6].replace(",", "")),
            )
        elif name == "common_net":
            row.update(
                sold=int(m[2].replace(",", "")), **facility(net=m[3].replace(",", ""))
            )
        elif name == "common_suspended":
            from decimal import Decimal

            row.update(
                agreement=m[2],
                **facility(
                    gross=str(Decimal(m[3]) * 1000000), rounded=True, status="suspended"
                ),
            )
        else:
            row.update(
                raw_amount=m[2],
                scale_review=True,
                **facility(status="conditional", rounded=True),
            )
        yield row
