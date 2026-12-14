"""Validate first. The caller commits only complete snapshots."""

import csv
import datetime as dt
import json
import re
from decimal import Decimal

from contracts import timestamp, validate_short_interest
from sources import SEC, initial, market, position
from transport import check, encode, sha

ACC = r"[0-9]{10}-[0-9]{2}-[0-9]{6}"


def filings(page, cik, key, observed):
    fields = (
        "accessionNumber",
        "form",
        "filingDate",
        "acceptanceDateTime",
        "primaryDocument",
    )
    check(all(isinstance(page.get(k), list) for k in fields), "missing filing column")
    check(
        all(isinstance(a, list) and len(a) == len(page["form"]) for a in page.values()),
        "ragged filing columns",
    )
    result = {}
    for i, (a, form, day, accepted, primary) in enumerate(
        zip(*(page[k] for k in fields))
    ):
        check(
            re.fullmatch(ACC, a) and form.strip() and isinstance(primary, str),
            "filing format",
        )
        check(timestamp(accepted) <= timestamp(observed), "future acceptance")
        check(dt.date.fromisoformat(day).isoformat() == day, "filing date")
        check(a not in result, "duplicate accession")
        row = {k: v[i] for k, v in page.items()}
        result[a] = (
            cik,
            a,
            form,
            day,
            accepted,
            primary.strip() or None,
            sha(encode(row)),
            key,
            i,
        )
    return result


def issuer(s, row):
    cik = row["cik"]
    k = "sub_" + cik
    d = json.loads(s.request(k, SEC + "/submissions/CIK" + cik + ".json"))
    check(
        str(d["cik"]).zfill(10) == cik and len(d["tickers"]) == len(d["exchanges"]),
        "CIK mismatch",
    )
    check(
        (row["symbol"], row["venue"]) in zip(d["tickers"], d["exchanges"]),
        "identity changed " + cik,
    )
    parts = d["filings"]
    result = filings(parts["recent"], cik, k, s.used[k]["received"])
    check(result and isinstance(parts["files"], list), "missing recent/history")
    for item in parts["files"]:
        name = item["name"]
        check(
            re.fullmatch("CIK" + cik + r"-submissions-[0-9]+\.json", name),
            "history path",
        )
        key = name[:-5]
        page = json.loads(s.request(key, SEC + "/submissions/" + name))
        older = filings(page, cik, key, s.used[key]["received"])
        check(older and len(older) == item["filingCount"], "incomplete history")
        check(
            (min(page["filingDate"]), max(page["filingDate"]))
            == (item["filingFrom"], item["filingTo"]),
            "history range",
        )
        check(not result.keys() & older.keys(), "overlapping history")
        result.update(older)
    return result


def directory(raw, venue, asof):
    lines = raw.decode("utf-8-sig").splitlines()
    footer = lines[-1].split("|")[0]
    creation = dt.datetime.strptime(footer, "File Creation Time: %m%d%Y%H:%M")
    check(creation.date() == asof, "directory date mismatch")
    field = "Symbol" if venue == "nas" else "ACT Symbol"
    data = {}
    for r in csv.DictReader(lines[:-1], delimiter="|"):
        check(
            None not in r and None not in r.values() and r[field],
            "invalid symbol record",
        )
        if r["Test Issue"] == "N" and r["ETF"] == "N":
            check(r[field] not in data, "duplicate directory symbol")
            data[r[field]] = r
    check(data, "empty directory")
    return data


def identities(s, rows, asof):
    d = json.loads(s.request(*next(initial([]))))
    check(d["fields"] == ["cik", "name", "ticker", "exchange"], "SEC mapping schema")
    ns = directory(s.request("nas", dict(initial([]))["nas"]), "nas", asof)
    ot = directory(s.request("other", dict(initial([]))["other"]), "other", asof)
    for r in rows:
        sym, venue = r["symbol"], r["venue"]
        matches = [(str(c).zfill(10), v) for c, n, t, v in d["data"] if t == sym]
        check(matches == [(r["cik"], venue)], "ticker mismatch " + sym)
        ok = {
            "Nasdaq": sym in ns and sym not in ot,
            "NYSE": sym in ot and ot[sym]["Exchange"] in ("A", "N") and sym not in ns,
            "OTC": not {sym, r["legacy"]}.intersection(ns)
            and not {sym, r["legacy"]}.intersection(ot),
        }
        check(ok[venue], "directory mismatch " + sym)
    return len(ns) + len(ot)


def daily(s, days, filing_map):
    from sources import index_url

    hits = {}
    total = 0
    for day in days:
        key = "index_" + day.strftime("%Y%m%d")
        records = json.loads(s.request(key, index_url(day)))
        check(isinstance(records, list) and records, "empty index")
        total += len(records)
        for r in records:
            cik = str(r["cik"]).zfill(10)
            if cik not in filing_map:
                continue
            match = re.fullmatch(
                r"edgar/data/([0-9]+)/(" + ACC + r")\.txt", r["fileName"]
            )
            check(match and match[1].zfill(10) == cik, "index path")
            acc = match[2]
            check(acc in filing_map[cik], "unmatched daily index " + acc)
            rec = filing_map[cik][acc]
            check(
                rec[2] == r["formType"] and rec[3].replace("-", "") == r["dateFiled"],
                "index conflict " + acc,
            )
            hits.setdefault((cik, acc), []).append(day.isoformat())
    for cik, records in filing_map.items():
        for acc, rec in records.items():
            if rec[3] in {x.isoformat() for x in days}:
                check((cik, acc) in hits, "filing missing from daily index " + acc)
    return total, hits


def body_check(data, cik, acc):
    header, sep, _ = data.partition(b"<DOCUMENT>")
    check(
        sep
        and b"<SEC-DOCUMENT>" in header
        and data.rstrip().endswith(b"</SEC-DOCUMENT>"),
        "incomplete submission",
    )
    check(
        re.search(rb"ACCESSION NUMBER:\s*" + acc.encode() + rb"\s", header),
        "document accession",
    )
    check(
        re.search(rb"CENTRAL INDEX KEY:\s*" + cik.encode() + rb"\s", header),
        "document CIK",
    )
    count = re.search(rb"PUBLIC DOCUMENT COUNT:\s*([0-9]+)", header)
    check(count and int(count[1]) == data.count(b"<DOCUMENT>"), "document count")
    check(
        data.count(b"<DOCUMENT>") == data.count(b"</DOCUMENT>"), "truncated attachment"
    )
    return data.count(b"<DOCUMENT>")


def short_data(s, day):
    reg, vol, parts = [s.request(*r) for r in market(day)]
    lines = reg.decode().splitlines()
    check(re.fullmatch(day.strftime("%Y%m%d") + r"[0-9]{6}", lines[-1]), "SHO date")
    threshold = {}
    for r in csv.DictReader(lines[:-1], delimiter="|"):
        check(
            r["Symbol"] not in threshold and r["Reg SHO Threshold Flag"] in ("Y", "N"),
            "SHO entry",
        )
        threshold[r["Symbol"]] = r["Reg SHO Threshold Flag"]
    check(threshold, "empty SHO")
    lines = vol.decode().splitlines()
    check(len(lines) > 2 and int(lines[-1]) == len(lines) - 2, "volume footer")
    volume = {}
    for r in csv.DictReader(lines[:-1], delimiter="|"):
        check(
            r["Date"] == day.strftime("%Y%m%d") and r["Symbol"] not in volume,
            "volume date or duplicate",
        )
        check(
            0
            <= Decimal(r["ShortVolume"])
            <= Decimal(r["TotalVolume"])
            < Decimal("Infinity"),
            "invalid volume",
        )
        volume[r["Symbol"]] = r["ShortVolume"]
    dates = json.loads(parts)["availablePartitions"]
    settle = max(p["partitions"][0] for p in dates)
    check(dt.date.fromisoformat(settle) <= day, "settlement after session")
    data = []
    expected = None
    for offset in range(0, 100000, 5000):
        page = json.loads(s.request(*position(offset, settle)))
        check(isinstance(page, list) and len(page) <= 5000, "SI pagination")
        headers = s.used["si_" + str(offset)]["pagination"]
        total = int(headers["record-total"])
        if expected is None:
            expected = total
        check(
            total == expected
            and int(headers["record-offset"]) == offset
            and int(headers["record-limit"]) == 5000
            and len(page) == min(5000, total - offset),
            "SI page missing rows",
        )
        data.extend(page)
        if len(data) == expected:
            break
    else:
        raise ValueError("no terminal SI page")
    check(len(data) == expected, "SI incomplete")
    validate_short_interest(data, settle)
    si = {r["symbolCode"]: r["currentShortPositionQuantity"] for r in data}
    return settle, si, volume, threshold
