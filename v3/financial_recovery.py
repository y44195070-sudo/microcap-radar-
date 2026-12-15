"""Conservative fallback pairs, not a replacement for the original facts."""

import re
from datetime import date

from liquidity import runway
from transport import check

AM = r"([0-9]{1,3}(?:,[0-9]{3})+)(?![0-9,.])"


def find(t, pat):
    mm = list(re.finditer(pat, t, re.IGNORECASE))
    if not mm or len({x.groups() for x in mm}) != 1:
        return None
    return mm[0]


def direct(t, form):
    if form not in ("6-K", "20-F"):
        return []
    if "statements of cash flows" not in t.lower():
        return []
    rows = []

    def pair(unit, scale, year, md, bal, flow, header):
        start, end = md
        if year not in t:
            return
        h = find(t, header)
        if not h:
            return
        b = find(t, bal)
        if not b:
            return
        f = find(t[h.end() : h.end() + 8500], flow)
        if not f:
            return
        if b.start() > h.start():
            return
        if int(year) < 2000 or int(f[1].replace(",", "")) == 0:
            return
        rows.append(
            {
                "method": "table",
                "unit": unit,
                "start": str(int(year) - (start > "01-01")) + "-" + start,
                "end": year + "-" + end,
                "cash": int(b[1].replace(",", "")) * scale,
                "operating": -int(f[1].replace(",", "")) * scale,
                "scale": scale,
                "offsets": [b.start(), h.start(), h.end() + f.start()],
            }
        )

    for y in sorted(set(re.findall(r"(?:June 30|December 31|March 31), (20\d\d)", t))):
        prev = str(int(y) - 1)
        if form == "6-K":
            h = r"statements of cash flows "
            md = ("01-01", "06-30")
            for scale, unit in [(1000, "thousands"), (1, "Renminbi")]:
                b = (
                    r"balance sheets \(Amounts in "
                    + unit
                    + r".{0,180}?June 30, "
                    + y
                    + r" (?:\(unaudited\) )?RMB RMB US\$ Assets Current assets: Cash(?: and cash equivalents)? [\d,]+ "
                    + AM
                )
                head = (
                    h
                    + r"\(Amounts in "
                    + unit
                    + r".{0,125}?six[ -]months ended June 30, "
                    + prev
                    + " "
                    + y
                    + " (?:"
                    + y
                    + r" )?RMB RMB US\$"
                )
                pair(
                    "CNY",
                    scale,
                    y,
                    md,
                    b,
                    r"Net cash used in operating activities \([\d,]+ \) \(" + AM + " ",
                    head,
                )
            pair(
                "USD",
                1,
                y,
                md,
                r"balance sheets \(Expressed in U.S. Dollars, except for the number of shares\) June 30, "
                + y
                + " December 31, "
                + prev
                + r" \(Unaudited\) Assets Current assets Cash and cash equivalents \$ "
                + AM,
                r"Net cash \(used in\) provided by operating activities \(" + AM + " ",
                h
                + r"\(Expressed in U.S. Dollars\) Six Months Ended June 30, "
                + y
                + " "
                + prev,
            )
            pair(
                "USD",
                1,
                y,
                md,
                "statements of financial position Note As of June 30, "
                + y
                + r" \(Unaudited\) December 31, "
                + prev
                + r" \(Audited\) US\$ US\$ ASSETS.{0,1300}?Cash and bank balances \d+ "
                + AM,
                r"Net cash \(used in\) / generated from operating activities \("
                + AM
                + " ",
                h
                + "Notes Six months ended June 30, "
                + y
                + " Six months ended June 30, "
                + prev
                + r" US\$ US\$",
            )
        else:
            md = ("01-01", "12-31")
            pair(
                "USD",
                1000,
                y,
                md,
                "statements of financial position USD in thousands December 31, Note "
                + y
                + " "
                + prev
                + r" ASSETS CURRENT ASSETS: Cash and cash equivalents \d+ "
                + AM,
                r"Net cash used in operating activities \(" + AM + " ",
                "statements of cash flows USD in thousands Year ended December 31, "
                + y
                + " "
                + prev
                + r" \d{4} USD in thousands",
            )
            pair(
                "USD",
                1,
                y,
                md,
                "Expressed in United States Dollars As of December 31, As of December 31, Assets Notes "
                + y
                + " "
                + prev
                + r" Current assets Cash and cash equivalents \d+ \$ "
                + AM,
                r"Net cash flows \(used in\) from operating activities \(" + AM + " ",
                "Statements of Cash Flows For the Years Ended December 31, "
                + y
                + " and "
                + prev
                + r" and \d{4} Expressed in United States Dollars Notes "
                + y,
            )
            pair(
                "KRW",
                1000,
                y,
                md,
                "statements of financial position As of December 31, "
                + y
                + " and "
                + prev
                + r".{0,76}?\(In thousands of Korean won\) Assets Cash and cash equivalents [\d, ]+₩ "
                + AM,
                r"Net cash outflow from operating activities \(" + AM + " ",
                "statements of cash flows For the Years Ended December 31, "
                + y
                + ", "
                + prev
                + r" and \d{4} Note "
                + y
                + r" \d{4} \d{4} \(In thousands of Korean won\)",
            )
            pair(
                "HKD",
                1,
                y,
                ("04-01", "03-31"),
                "statements of financial position as at March 31, "
                + y
                + " and "
                + prev
                + " "
                + y
                + " "
                + prev
                + r" Notes HK\$ HK\$ ASSETS Current assets Cash and cash equivalent \d+ "
                + AM,
                r"NET CASH \(USED IN\) GENERATE FROM OPERATING ACTIVITIES \("
                + AM
                + " ",
                "statements of cash flows for the years ended March 31, "
                + y
                + r".{0,135}?HK\$",
            )
            pair(
                "HKD",
                1,
                y,
                ("04-01", "03-31"),
                "As at March 31, Note "
                + prev
                + " "
                + y
                + r" HKD HKD.{0,700}?Cash and bank balances [\d,]+ "
                + AM
                + " Total current assets",
                r"Net cash provided by/\(used in\) operating activities [\d,]+ \([\d,]+ \) \("
                + AM
                + " ",
                r"statements of cash flows \d{4} "
                + prev
                + " "
                + y
                + r" Year ended March 31, \d{4} "
                + prev
                + " "
                + y
                + " HKD HKD HKD",
            )
    return rows


def tagged(t, ns, acc, filing):
    def values(tag):
        for u, items in ns.get(tag, {}).get("units", {}).items():
            if not re.fullmatch("[A-Z]{3}", u):
                continue
            for i, r in enumerate(items):
                if r["accn"] == acc and r["filed"] == filing and r["end"] <= filing:
                    yield (u, r["end"]), r, (tag, u, i)

    op = "NetCashProvidedByUsedInOperatingActivities"
    tags = [
        "CashAndCashEquivalentsAtCarryingValue",
        "Cash",
        "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",
    ]
    flows = list(values(op))
    if not flows:
        return []
    end = max(key[1] for key, _, _ in flows)
    result = []
    for tag in tags:
        for key, r, p in values(tag):
            unit, e = key
            if e != end or "start" in r or r["val"] < 0:
                continue
            cash = re.escape(f"{r['val']:,}")
            cm = find(
                t,
                r"\b(?:current assets:?|ASSETS) cash(?: and cash equivalents)? (?:[£$] |[\d,]+ ){0,4}"
                + cash
                + r"(?![\d,.])",
            )
            if not cm:
                continue
            # A combined cash tag alone is insufficient. Require an explicit
            # balance sheet cash row and a matching standalone displayed amount.
            if (
                tag == tags[-1]
                and "cash and cash equivalents" not in cm[0].lower()
                and (
                    not re.search(
                        r"current assets:? cash (?:[£$] |[0-9,]+ ){0,4}"
                        + cash
                        + r"(?![0-9,.])",
                        t,
                        re.IGNORECASE,
                    )
                    or re.search(r"restricted cash", t, re.IGNORECASE)
                )
            ):
                continue
            for k, f, fp in flows:
                if k != key or f["val"] >= 0:
                    continue
                days = (date.fromisoformat(e) - date.fromisoformat(f["start"])).days + 1
                if not 60 <= days <= 380:
                    continue
                fm = find(
                    t,
                    r"\b(?:net )?cash (?:flows )?[^.]{0,34}?operating activities (?:[($)\d, ]{0,75})\("
                    + re.escape(f"{-f['val']:,}")
                    + r" ?\)",
                )
                if fm:
                    result.append(
                        {
                            "method": "tag_and_table",
                            "unit": unit,
                            "start": f["start"],
                            "end": e,
                            "cash": r["val"],
                            "operating": f["val"],
                            "scale": 1,
                            "offsets": [cm.start(), fm.start()],
                            "pointers": [p, fp],
                        }
                    )
    return result


def choose(rows, asof):
    if not rows:
        return None
    for r in rows:
        check(r["start"] <= r["end"] <= r["filed"] <= asof, "period")
    latest = max(r["end"] for r in rows)
    group = [r for r in rows if r["end"] == latest]
    if len({(r["start"], r["acc"], r["part"], r["method"]) for r in group}) != 1:
        return None
    for u in {r["unit"] for r in group}:
        if len({(r["cash"], r["operating"]) for r in group if r["unit"] == u}) != 1:
            return None
    units = {r["unit"] for r in group}
    if len(units - {"USD"}) > 1:
        return None
    if any(r["operating"] >= 0 or r["cash"] < 0 for r in group):
        return None
    if len(units) > 1:
        ratios = [r["cash"] / abs(r["operating"]) for r in group]
        if max(ratios) > min(ratios) * 1.01:
            return None
    best = next(r for r in group if r["unit"] != "USD" or len(units) == 1)
    days = (date.fromisoformat(latest) - date.fromisoformat(best["start"])).days + 1
    return best | {
        "history": runway(best["cash"], best["operating"], days, latest, asof)
    }


EVENTS = {
    "reported_loan": r"On (?P<day>[A-Za-z]+ \d+, \d{4}), .{1,45}?made unsecured loans to the Company in the principal amounts of \$(?P<first>[\d,]+) and \$(?P<second>[\d,]+), evidenced by Demand Promissory Notes.{0,390}?payable upon the earlier of (?P<due>[A-Za-z]+ \d+, \d{4}) and demand",
    "gross_only": r"On (?P<day>[A-Za-z]+ \d+, \d{4}), the Company completed a public offering and received gross proceeds of approximately \$(?P<millions>\d+(?:\.\d+)?) million",
    "request_only": r"On (?P<day>[A-Za-z]+ \d+, \d{4}), the Company executed Amendment.{1,220}?the Company requested a one-time advance of \$(?P<millions>\d+(?:\.\d+)?) million",
}


def followups(t, end, filed):
    from datetime import datetime

    out = {}
    for rule, p in EVENTS.items():
        for m in re.finditer(p, t, re.IGNORECASE):
            day = datetime.strptime(m["day"], "%B %d, %Y").date().isoformat()
            if end < day <= filed:
                key = (rule, tuple(m.groups()))
                event = out.setdefault(
                    key,
                    {
                        "rule": rule,
                        "date": day,
                        "offsets": [],
                        "values": m.groupdict(),
                        "net_cash": None,
                    },
                )
                event["offsets"].append(m.start())
    return list(out.values())
