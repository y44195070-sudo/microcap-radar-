"""Supplementary text flags for already validated schedules. No attribution to other parties."""

import re
from html import unescape


def rights(xml):
    text = " ".join(
        unescape(re.sub(r"<[^>]+>", " ", xml.decode("utf-8", errors="replace"))).split()
    )
    flags = []
    for key, pattern in [
        ("acquisition_right", r"right to acquire|may be acquired|issuable upon"),
        ("warrant", r"\bwarrants?\b"),
        ("blocker", r"ownership limitation|beneficial ownership cap"),
        ("disclaimer", r"disclaims? beneficial ownership"),
    ]:
        m = re.search(pattern, text, re.I)
        if m:
            flags.append(key)
    m = re.search(
        r"the fund currently owns no shares as of the date of the filing, has the right to acquire ([\d,]+) shares upon exercise of outstanding warrants as of the date of the filing",
        text,
        re.I,
    )
    observation = None
    if m and re.fullmatch(r"[1-9]\d{0,2}(?:,\d{3})*", m[1]):
        observation = {
            "party": "fund",
            "issued_held": 0,
            "right_to_acquire": int(m[1].replace(",", "")),
            "evidence": m[0],
        }
    return {"flags": flags, "filing_date_candidate": observation}
