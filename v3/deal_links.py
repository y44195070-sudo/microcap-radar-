"""Read a completed D13 snapshot and its raw SEC cache. No DB writes or delivery."""
import json
import re
import sys
from collections import defaultdict
from decimal import Decimal
from html import escape
from pathlib import Path
from urllib.parse import quote
from filing_queue import analyze, split_submission, timestamp
from queue_ui import render
from transport import check

DATE = r"([A-Z][a-z]+ \d{1,2}, 20\d\d)"
NUMBER = r"([\d,]+)"


def one(pattern, text):
    hits = re.findall(pattern, text, re.I)
    check(len(hits) == 1, "missing or ambiguous evidence: " + pattern)
    return hits[0]


def number(pattern, text):
    return int(one(pattern, text).replace(",", ""))


def inspect(row, cache):
    digest = row["digest"]
    check(re.fullmatch("[a-f0-9]{64}", digest), "digest")
    raw = (cache / digest).read_bytes()
    name = row["url"].split("/")[-1]
    d = dict(row, primary=name, sha256=digest, accepted=row["known"])
    check(analyze(d, raw) == row, "report differs from raw")
    parts = list(split_submission(raw, row["cik"], row["source"], row["form"], name))

    def exhibit(kind):
        [(p, text)] = [(p, t) for p, _, t in parts if p["kind"] == kind and t]
        check(re.fullmatch(r"[\w.-]+", p["name"]), "unsafe exhibit")
        return text, dict(kind=kind, url=row["url"].rsplit("/", 1)[0]+"/"+quote(p["name"]),
                          sha256=p["sha256"])

    [main] = [t for p, _, t in parts if p["main"]]
    return main, exhibit


def key(row, text):
    [registration] = sorted(set(re.findall(r"333-\d+", text)))
    if row["kind"] == "ceiling":
        day = one("securities purchase agreement dated "+DATE, text[:2000])
        units = number("We are offering "+NUMBER+" common units", text[:2000])
        price = one(r"public offering price per Common Unit is \$([\d.]+)\.", text[:2000])
    else:
        day = one("Securities Purchase Agreement On "+DATE, text)
        units = number(r"Offering”\) of "+NUMBER+" units", text)
        price = one(r"offering price was \$([\d.]+) per Class", text)
    return row["cik"], registration, day, units, price


def reconcile_units(units, issued, early, original, remaining, warrants, terms, limits):
    check(0 <= early <= issued <= units and remaining >= 0 and
          original == early + remaining and issued + remaining == units == warrants,
          "unit mismatch")
    floor, strike, factor = map(Decimal, (terms["floor"], terms["strike"], terms["factor"]))
    cash, alternative = (int(limits[k].replace(",", "")) for k in ("cash","maximum"))
    check(0 < floor <= strike and floor == Decimal(limits["floor"]) and factor > 0
          and cash * floor == warrants * strike and cash * factor == alternative,
          "scenario mismatch")
    return dict(issued=issued, included=early, remaining=remaining, units=units,
                scenarios=dict(cash=cash, alternative=alternative), floor=str(floor))


def offering(identity, prospectus, closing, text, exhibit):
    _, registration, day, units, price = identity
    pre, a = exhibit("EX-4.1")
    common, b = exhibit("EX-4.2")
    spa, c = exhibit("EX-10.2")
    terms = closing["values"]
    check("REGISTERED PRE-FUNDED WARRANT" in pre and "REGISTERED COMMON WARRANT" in common
          and "SECURITIES PURCHASE AGREEMENT" in spa and "dated as of "+day in spa
          and "means $"+terms["floor"]+"." in common
          and "shall be $"+terms["strike"]+"," in common
          and "multiplied by (ii) "+terms["factor"]+"." in common, "contract mismatch")
    values = reconcile_units(units, int(terms["issued"].replace(",","")),
        number(r"including "+NUMBER+" Class A Ordinary Shares issued upon the pre-closing exercise", text),
        number("Warrant Shares: "+NUMBER, pre),
        number(r"\(ii\) Pre-Funded Warrants to purchase up to "+NUMBER, text),
        number("Warrant Shares: "+NUMBER, common), terms, prospectus["values"])
    return dict(type="offering", registration=registration, agreement=day, price=price,
                exhibits=[a,b,c], **values)


def amendment(text, exhibit, floor):
    change, a = exhibit("EX-10.1")
    restated, b = exhibit("EX-4.1")
    day = one("as previously disclosed, on "+DATE, text)
    effective = one("dated as of "+DATE, change)
    amount = number(r"original principal amount of \$"+NUMBER, text)
    holder = one(r"issued to ([^“]+) \(“", text)
    check("On "+effective+", the Company" in text and "to "+holder+" (" in change
          and "order of "+holder+"," in restated and "on "+day+" in the original" in change
          and "Issuance Date: "+day in restated and "AMENDED AND RESTATED" in restated
          and amount == number(r"original principal amount of \$"+NUMBER, change)
          == number(r"Original Principal Amount: \$"+NUMBER, restated)
          and one(r"Floor Price” means \$(\d+\.\d+)", restated) == floor, "note mismatch")
    return dict(type="amendment", issued_on=day, effective=effective, holder=holder,
                original_principal=amount, floor=floor, exhibits=[a,b])


def build(rows, cache):
    groups = defaultdict(list)
    linked, pending, seen = [], {}, set()
    for r in sorted(rows, key=lambda x:(timestamp(x["known"]),x["source"])):
        acc = r["source"]
        check(acc not in seen, "duplicate accession")
        seen.add(acc)
        if r["kind"] not in ("ceiling","closed","note"):
            continue
        text, exhibit = inspect(r, cache)
        pending[acc] = "검토 필요"
        try:
            if r["kind"] == "note":
                result = amendment(text, exhibit, r["values"]["floor"])
                linked.append(dict(result, symbol=r["symbol"], sources=[acc], known=r["known"]))
                del pending[acc]
            else:
                groups[key(r,text)].append((r,text,exhibit))
        except ValueError as error:
            pending[acc] = str(error)
    for identity, items in groups.items():
        try:
            check(len(items)==2, "missing or ambiguous pair")
            (p,_,_), (c,text,exhibit) = items
            check((p["kind"],c["kind"])==("ceiling","closed") and p["symbol"]==c["symbol"],
                  "unexpected filing order")
            result = offering(identity,p,c,text,exhibit)
            sources = [p["source"],c["source"]]
            linked.append(dict(result,symbol=c["symbol"],sources=sources,known=c["known"]))
            for acc in sources:
                del pending[acc]
        except ValueError as error:
            for r,_,_ in items:
                pending[r["source"]] = str(error)
    return dict(linked=linked, pending=pending, outside_scope=len(seen)-len(pending)
                -sum(len(x["sources"]) for x in linked))


def panel(book, rows):
    h = escape
    refs = {r["source"]:r for r in rows}
    blocks = []
    for item in book["linked"]:
        if item["type"]=="offering":
            title = "직접공모 1건 · 투자설명서와 종결 공시"
            s = item["scenarios"]
            body = (f'종결 시 발행 {item["issued"]:,}주에 사전 행사 {item["included"]:,}주 포함. '
                    f'미행사 선납형 워런트 {item["remaining"]:,}주를 합쳐 {item["units"]:,}주 기준입니다.'
                    f'<br>일반 워런트가 ${item["floor"]}까지 조정될 경우 전량 현금 행사 {s["cash"]:,}주 '
                    f'또는 대체 무현금 행사 {s["alternative"]:,}주입니다. 두 경우는 합산하지 않습니다.')
        else:
            title = "전환사채 변경 · 변경 계약과 개정 사채"
            body = (f'{h(item["issued_on"])} 발행분 · 최초 원금 ${item["original_principal"]:,} · '
                    f'{h(item["effective"])} 변경 · 전환가 하한 ${h(item["floor"])}. '
                    '최초 원금은 신규 조달액이나 현재 잔액으로 합산하지 않습니다.')
        links = [(refs[k]["form"],refs[k]["url"]) for k in item["sources"]]
        links += [(x["kind"],x["url"]) for x in item["exhibits"]]
        anchors = " ".join(f'<a href="{h(url)}">{h(label)}</a>' for label,url in links)
        blocks.append(f'<div><b>{h(item["symbol"])}　{title}</b><p>{body}</p>{anchors}</div>')
    return ('<aside class="deals"><strong>기간 말 기준 · 계약 대조</strong>'
            + "".join(blocks)+f'<small>연결 보류 {len(book["pending"])}건 · 규칙 대상 외 {book["outside_scope"]}건'
            ' · 현재 유통량은 미산정</small></aside>')


STYLE = """.deals{background:#132639;border:1px solid #2a4258;border-radius:16px;padding:16px;margin-bottom:18px;font-size:14px}
.deals strong,.deals a{color:#79e4cc}.deals div{border-top:1px solid #32495d;padding-top:12px;margin:12px 0}
.deals p,.deals small{color:#c2d1df;margin-top:6px}.deals a{display:inline-block;padding:10px 12px 6px 0}"""


def output(batch, cache):
    page = render(batch)
    book = build(batch["reports"], cache)
    marker = '<input type="radio" name="filter"'
    check(marker in page, "missing filter")
    return book, page.replace("</style>",STYLE+"</style>",1).replace(
        marker,panel(book,batch["reports"])+marker,1)


if __name__ == "__main__":
    source, cache, destination = map(Path,sys.argv[1:])
    book, page = output(json.loads(source.read_bytes()),cache)
    destination.write_text(page,encoding="utf8")
    print(json.dumps(book,ensure_ascii=False,indent=2))
