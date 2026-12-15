"""Parse ownership disclosures without interpreting beneficial ownership as locked stock."""

import re
import xml.etree.ElementTree as ET
from datetime import date, datetime
from decimal import Decimal

from filing_text import split_submission
from transport import check

KINDS = {"3", "4", "5", "SCHEDULE 13D", "SCHEDULE 13G"}


def read(node, path, required=False):
    found = node.findall(path)
    check(len(found) <= 1, "ambiguous " + path)
    v = (found[0].text or "").strip() if found else ""
    if required:
        check(v, "missing " + path)
    return v or None


def qty(value):
    if value is None:
        return None
    if not re.fullmatch(r"(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?", value):
        return None
    return format(Decimal(value.replace(",", "")), "f")


def day(s):
    if "/" in s:
        return datetime.strptime(s, "%m/%d/%Y").date().isoformat()
    return date.fromisoformat(s).isoformat()


def identity(value):
    check(re.fullmatch("[0-9]{1,10}", value) and int(value) > 0, "issuer identity")
    return value.zfill(10)


def schedule(root, kind):
    head = root.find("formData/coverPageHeader")
    check(head is not None, "schedule header")
    is_d = kind == "SCHEDULE 13D"
    c = identity(
        read(head, "issuerInfo/" + ("issuerCIK" if is_d else "issuerCik"), True)
    )
    event = day(
        read(
            head,
            "dateOfEvent" if is_d else "eventDateRequiresFilingThisStatement",
            True,
        )
    )
    title = read(head, "securitiesClassTitle", True)
    people = root.findall(
        "formData/"
        + (
            "reportingPersons/reportingPersonInfo"
            if is_d
            else "coverPageHeaderReportingPersonDetails"
        )
    )
    check(people, "missing cover")
    rows = []
    for person in people:
        raw = read(
            person,
            "aggregateAmountOwned"
            if is_d
            else "reportingPersonBeneficiallyOwnedAggregateNumberOfShares",
        )
        source = "cover"
        if not is_d and raw is None and len(people) == 1:
            item = read(root, "formData/items/item4/amountBeneficiallyOwned")
            if qty(item) is not None:
                raw = item
                source = "item4_single_reporter"
        prefix = "" if is_d else "reportingPersonBeneficiallyOwnedNumberOfShares/"
        rows.append(
            dict(
                name=read(person, "reportingPersonName", True),
                owner_cik=read(person, "reportingPersonCIK"),
                aggregate=qty(raw),
                amount_source=source if raw is not None else None,
                raw_amount=raw,
                reported_percent=read(
                    person, "percentOfClass" if is_d else "classPercent"
                ),
                shared_vote=qty(read(person, prefix + "sharedVotingPower")),
                shared_disposition=qty(read(person, prefix + "sharedDispositivePower")),
            )
        )
    return dict(
        issuer=c,
        event=event,
        security=title,
        cusips=[
            x.text for x in head.findall("issuerInfo/issuerCusips/issuerCusipNumber")
        ],
        people=rows,
        overlap_review=len(rows) > 1
        or any(
            Decimal(r["shared_vote"] or "0") or Decimal(r["shared_disposition"] or "0")
            for r in rows
        ),
    )


def insider(root):
    c = identity(read(root, "issuer/issuerCik", True))
    people = []
    for person in root.findall("reportingOwner"):
        people.append(
            dict(
                name=read(person, "reportingOwnerId/rptOwnerName", True),
                owner_cik=identity(read(person, "reportingOwnerId/rptOwnerCik", True)),
                roles=[
                    r
                    for r in ["isDirector", "isOfficer", "isTenPercentOwner", "isOther"]
                    if (read(person, "reportingOwnerRelationship/" + r) or "").lower()
                    in ("true", "1")
                ],
            )
        )
    check(people, "missing owners")
    entries = []
    for kind in ["nonDerivative", "derivative"]:
        for action in ["Holding", "Transaction"]:
            for item in root.findall(kind + "Table/" + kind + action):
                when = read(item, "transactionDate/value")
                entries.append(
                    dict(
                        category=kind,
                        action=action,
                        security=read(item, "securityTitle/value"),
                        date=day(when) if when else None,
                        code=read(item, "transactionCoding/transactionCode"),
                        direction=read(
                            item,
                            "transactionAmounts/transactionAcquiredDisposedCode/value",
                        ),
                        change=qty(
                            read(item, "transactionAmounts/transactionShares/value")
                        ),
                        after=qty(
                            read(
                                item,
                                "postTransactionAmounts/sharesOwnedFollowingTransaction/value",
                            )
                        ),
                        ownership=read(
                            item, "ownershipNature/directOrIndirectOwnership/value"
                        ),
                        underlying=qty(
                            read(
                                item,
                                "underlyingSecurity/underlyingSecurityShares/value",
                            )
                        ),
                        footnotes=sorted(
                            {n.get("id", "") for n in item.iter("footnoteId")}
                        ),
                    )
                )
    return dict(
        issuer=c,
        event=day(read(root, "periodOfReport", True)),
        people=people,
        entries=entries,
        overlap_review=len(people) > 1 or any(e["ownership"] != "D" for e in entries),
    )


def parse(xml, cik, form, filed):
    body = xml.strip().removeprefix(b"<XML>").removesuffix(b"</XML>").strip()
    check(
        len(body) < 8000000
        and not re.search(rb"<!(?!--|\[CDATA\[)", body)
        and b"\0" not in body,
        "unsafe XML",
    )
    root = ET.fromstring(body)
    for el in root.iter():
        el.tag = el.tag.split("}")[-1]
    kind = form.removesuffix("/A")
    check(kind in KINDS, "unsupported form")
    is_sched = kind.startswith("SCHEDULE")
    check(
        read(root, "headerData/submissionType" if is_sched else "documentType", True)
        == form,
        "form mismatch",
    )
    result = schedule(root, kind) if is_sched else insider(root)
    if result["issuer"] != cik:
        return {"status": "different_issuer", "issuer": result["issuer"]}
    check(
        result["event"] <= filed
        and all(not r["date"] or r["date"] <= filed for r in result.get("entries", [])),
        "future event",
    )
    return dict(status="review", amendment=form.endswith("/A"), **result)


def submission(raw, c, a, form, filed, primary):
    parts = list(split_submission(raw, c, a, form, primary))
    ((part, body, _),) = [x for x in parts if x[0]["main"]]
    return {"part": part, **parse(body, c, form, filed)}


def bounds(total, blocks, *, basis, asof, complete=False):
    """Historical tradable supply envelope. Each block must be a disjoint issued lot."""
    check(type(total) is int and total > 0 and basis and day(asof) == asof, "basis")
    lots = {}
    for x in blocks:
        check(
            x["basis"] == basis
            and x["asof"] == asof
            and x["source"]
            and x["lot"]
            and x["disjoint"] is True,
            "unverified lot",
        )
        check(
            type(x["shares"]) is int
            and x["shares"] >= 0
            and x["state"] in ("restricted", "tradable", "unknown"),
            "lot data",
        )
        pair = x["shares"], x["state"]
        check(lots.setdefault(x["lot"], pair) == pair, "lot conflict")
    seen = sum(n for n, _ in lots.values())
    check(seen <= total and (not complete or seen == total), "coverage")
    low = sum(n for n, k in lots.values() if k == "tradable")
    high = total - sum(n for n, k in lots.values() if k == "restricted")
    return {
        "lower": low,
        "upper": high,
        "point": low if low == high and complete else None,
    }
