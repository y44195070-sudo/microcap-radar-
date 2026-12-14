"""Narrow cover-page grammar. Results are dated candidates only."""

import re

NUM = r"([1-9]\d{0,2}(?:,\d{3})+|[1-9]\d*)"
COVER = re.compile(
    r"\bUp to "
    + NUM
    + r" (Shares of Common Stock|(?:Class [A-Z] )?Ordinary Shares) (?:offered by the Selling Shareholders )?This prospectus relates to",
    re.IGNORECASE,
)
COMPONENT = re.compile(
    r"\([ivx]+\) (?:up to an additional )?"
    + NUM
    + r" (?:shares of Common Stock issuable upon the exercise of|Ordinary Shares issuable upon the (?:conversion|exercise) of|of which are held by) ",
    re.IGNORECASE,
)


def integer(x):
    return int(x.replace(",", ""))


def parse_cover(text):
    m = COVER.search(text[:20000])
    if not m:
        return None
    block = text[m.start() : m.start() + 1600]
    components = [
        {
            "shares": integer(x[1]),
            "start": m.start() + x.start(),
            "context": block[x.start() : x.end() + 110],
        }
        for x in COMPONENT.finditer(block)
    ]
    limit = integer(m[1])
    commitment = re.search(
        r"committed to purchase, at our discretion, up to \$" + NUM + r" (?:of|in)",
        block,
        re.IGNORECASE,
    )
    return {
        "start": m.start(),
        "context": block,
        "cover_shares": limit,
        "security": m[2],
        "components": components,
        "balances": (sum(x["shares"] for x in components) == limit)
        if components
        else None,
        "discretionary_dollar_cap": integer(commitment[1]) if commitment else None,
        "newly_issued": None,
        "saleable_now": None,
    }
