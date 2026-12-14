"""Pinned endpoints and deterministic request keys."""

import json
from pathlib import Path

from transport import check

SEC = "https://data.sec.gov"
ARCH = "https://www.sec.gov/Archives/edgar"
NAS = "https://www.nasdaqtrader.com/dynamic"
FIN = "https://api.finra.org/"
SI = "group/otcMarket/name/consolidatedShortInterest"


def seeds():
    rows = json.loads(Path(__file__).with_name("seed37.json").read_text())
    for k in ("legacy", "symbol", "cik"):
        check(len({x[k] for x in rows}) == len(rows) == 37, "seed identity")
    return rows


def index_url(day):
    return f"{ARCH}/daily-index/{day.year}/QTR{(day.month - 1) // 3 + 1}/index.{day:%Y%m%d}.json"


def initial(days):
    yield "ticker", "https://www.sec.gov/files/company_tickers_exchange.json"
    yield "nas", NAS + "/SymDir/nasdaqlisted.txt"
    yield "other", NAS + "/SymDir/otherlisted.txt"
    for day in days:
        yield "index_" + day.strftime("%Y%m%d"), index_url(day)
    for row in seeds():
        cik = row["cik"]
        yield "sub_" + cik, SEC + "/submissions/CIK" + cik + ".json"


def market(day):
    yield "reg", NAS + f"/symdir/regsho/nasdaqth{day:%Y%m%d}.txt"
    yield (
        "volume",
        f"https://cdn.finra.org/equity/regsho/daily/CNMSshvol{day:%Y%m%d}.txt",
    )
    yield "partitions", FIN + "partitions/" + SI


def facts(row):
    return "facts_" + row["cik"], SEC + "/api/xbrl/companyfacts/CIK" + row[
        "cik"
    ] + ".json"


def prefetch(store, requests):
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(max_workers=4) as pool:
        tasks = [(x[0], pool.submit(store.request, *x)) for x in requests]
        errors = []
        for k, task in tasks:
            try:
                task.result()
            except (ValueError, OSError, KeyError) as exc:
                errors.append(k + " " + str(exc)[:120])
        check(not errors, " | ".join(errors))


def document(cik, acc):
    import re

    check(
        re.fullmatch(r"\d{10}", cik) and re.fullmatch(r"\d{10}-\d{2}-\d{6}", acc),
        "invalid accession",
    )
    return (
        "doc_" + cik + "_" + acc,
        f"{ARCH}/data/{int(cik)}/{acc.replace('-', '')}/{acc}.txt",
    )


def position(offset, day):
    return (
        "si_" + str(offset),
        FIN + "data/" + SI,
        {
            "limit": 5000,
            "offset": offset,
            "compareFilters": [
                {
                    "fieldName": "settlementDate",
                    "compareType": "EQUAL",
                    "fieldValue": day,
                }
            ],
        },
    )
