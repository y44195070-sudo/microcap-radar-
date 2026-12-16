"""Reconcile original and amended note disclosures. Historical review only."""
import json
import re
import sys
from html import escape
from pathlib import Path
from urllib.parse import quote

import deal_links as deals
from contracts import timestamp
from filing_text import split_submission
from followup import iso
from reconcile import select, validate
from sources import document, seeds
from transport import Store, check, sha



def original(primary, note):
    day = deals.one("Third Closing On " + deals.DATE, primary)
    section = primary.split("Third Closing On ")[-1].split("In connection with")[0]
    check("issued and sold an additional senior secured convertible note" in section
          and "under the Third Note is not subject to any floor price" in section
          and "AMENDED AND RESTATED" not in note and "“Floor Price”" not in note,
          "unrecognized original terms")
    amount = deals.number(r"original principal amount of \$"+deals.NUMBER, section)
    cap = deals.number("subject to a cap of "+deals.NUMBER+" \\(the “Share Cap”", section)
    holder = deals.one(r"order of (.{1,100}?), a [A-Za-z]+ limited partnership", note)
    check(amount > 0 and cap > 0 and
          deals.one("SECURED CONVERTIBLE NOTE Issuance Date: "+deals.DATE, note) == day and
          deals.number(r"Original Principal Amount: \$"+deals.NUMBER, note) == amount and
          deals.number("conversion of this Note shall exceed "+deals.NUMBER+" Ordinary Shares", note) == cap
          and "“Share Cap”" in note, "primary and original exhibit disagree")
    return dict(issued_on=iso(day), original_principal=amount, holder=holder,
                cap=cap, floor=None, basis="issuance")


def revised(primary, note, terms):
    check("amendment to the Third Note" in primary and
          "removal of the Share Cap" in primary and "“Share Cap”" not in note
          and "true-up mechanism" in primary, "unverified amendment")
    ratio, day = deals.one(r"after giving effect to the Company’s 1-for-([0-9]+) "
                           r"reverse share split of the Ordinary Shares effective on "+deals.DATE, note)
    issued, effective, split = map(iso, (terms["issued_on"],terms["effective"],day))
    check(issued < split <= effective and int(ratio)>1, "split chronology")
    return dict(issued_on=issued, original_principal=terms["original_principal"],
                holder=terms["holder"], effective=effective, cap=None, floor=terms["floor"],
                basis="post_split", split_day=split, split_ratio=int(ratio))


def read(store, entry, role, row=None):
    cik, acc, form, day, known, name = entry[:6]
    key, url = document(cik,acc)
    raw = store.request(key,url)
    meta = validate(raw,entry,store)
    check(name == meta["primary"] and form == "6-K", "ambiguous filing")
    parts = list(split_submission(raw,cik,acc,form,name))
    [main] = [text for p,_,text in parts if p["main"]]
    [(p,note)] = [(p,t) for p,_,t in parts if p["kind"]=="EX-4.1"]
    root = url.rsplit("/",1)[0]+"/"
    check(all(re.fullmatch(r"[\w.-]+\.htm[l]?",x) for x in (name,p["name"])), "filename")
    if role == "original":
        values = original(main,note)
    else:
        check(row["digest"]==sha(raw) and row["known"]==known and row["filed"]==day
              and row["url"]==root+name and row["source"]==acc and row["cik"]==cik,
              "queue identity")
        text, exhibit = deals.inspect(row,store.root/"raw")
        terms = deals.amendment(text,exhibit,row["values"]["floor"])
        values = revised(main,note,terms)
        values["agreement"] = terms["exhibits"][0]["url"]
    observed = max(timestamp(store.used[k]["received"]) for k in (key,entry[7]))
    check(timestamp(known)<=observed and values.get("effective",values["issued_on"]) <= day,
          "impossible filing chronology")
    return dict(values, role=role, cik=cik, source=acc, known=known, filed=day,
                captured=observed.isoformat(), url=root+quote(name), exhibit=root+quote(p["name"]),
                digest=sha(raw), index_digest=store.used[entry[7]]["sha256"])


def identity(v):
    return tuple(v[k] for k in ("cik","issued_on","holder","original_principal"))


def history(events, cutoff, *, captured=True):
    """Return only disclosed versions. Default requires local evidence by cutoff."""
    cut = timestamp(cutoff)
    rows = [v for v in events if timestamp(v["known"]) <= cut
            and (not captured or timestamp(v["captured"]) <= cut)]
    rows.sort(key=lambda v:timestamp(v["known"]))
    if not rows or (captured and not any(v["role"]=="original" for v in rows)):
        return []
    check(len(rows)<=2 and [v["role"] for v in rows]==["original","change"][:len(rows)],
          "ambiguous or missing original")
    if len(rows)==2:
        a,b = rows
        check(identity(a)==identity(b) and a["source"]!=b["source"]
              and timestamp(a["known"]) < timestamp(b["known"]), "identity or order mismatch")
    return rows


def resolve(store, issuer, row):
    def entries(day):
        return [v for v in select(store,issuer,day,day)[1] if v[2]=="6-K"]
    check(row["symbol"]==issuer["symbol"] and row["cik"]==issuer["cik"], "issuer")
    [entry] = [x for x in entries(row["filed"]) if x[1]==row["source"]]
    change = read(store,entry,"change",row)
    # Never choose between several same-day filings by proximity alone.
    [prior] = entries(change["issued_on"])
    first = read(store,prior,"original")
    return history([first,change],change["known"],captured=False)


def collect(batch,store):
    issuers = {s["cik"]:s for s in seeds()}
    results, pending = [], []
    candidates = [r for r in batch["reports"] if r["kind"]=="note"]
    for row in candidates:
        try:
            pair = resolve(store,issuers[row["cik"]],row)
            results.append(dict(symbol=row["symbol"],versions=pair))
        except (KeyError,ValueError,OSError) as error:
            pending.append(dict(source=row["source"],reason=str(error)))
    unique = []
    for result in results:
        if sum(identity(x["versions"][0])==identity(result["versions"][0]) for x in results)>1:
            pending.append(dict(source=result["versions"][1]["source"],reason="multiple changes"))
        else:
            unique.append(result)
    return dict(mode="retrospective",linked=unique,pending=pending,eligible=len(candidates))


def panel(book):
    blocks = []
    for item in book["linked"]:
        a,b = item["versions"]
        def links(v):
            return (f'<a href="{escape(v["url"])}">6-K</a> '
                    f'<a href="{escape(v["exhibit"])}">사채 원문</a>')
        blocks.append(f"""<div><b>{escape(item['symbol'])} · 동일 사채 1건</b>
<p>{a['issued_on']} 발행 · 최초 원금 ${a['original_principal']:,}<br>
전환가 하한 없음 · 발행 당시 한도 {a['cap']:,}주</p>{links(a)}
<p>{b['split_day']} · {b['split_ratio']}주를 1주로 병합</p>
<p>{b['effective']} 계약 변경 · {b['filed']} 공시<br>
기존 주식 수 한도 삭제 · 병합 후 전환가 하한 ${escape(b['floor'])} · 조건부 현금 차액 정산</p>
{links(b)} <a href="{escape(b['agreement'])}">변경 계약</a>
<p>과거 한도는 현재 발행 가능량이 아닙니다. 변경으로 신규 원금을 더하지 않습니다.</p></div>""")
    return ('<aside class="deals"><strong>사채 변경 이력 · 공시 기준 사후 검토</strong>'
            + "".join(blocks)+f'<small>연결 {len(blocks)}건 · 보류 {len(book["pending"])}건</small></aside>')


def output(batch,store):
    _, page = deals.output(batch,store.root/"raw")
    book = collect(batch,store)
    marker = '<aside class="deals">'
    check(page.count(marker)==1,"deal panel")
    return book, page.replace(marker,panel(book)+marker,1)


if __name__=="__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("source",type=Path)
    parser.add_argument("cache",type=Path)
    parser.add_argument("html",type=Path)
    parser.add_argument("--fetch-missing",action="store_true",
                        help="Allow SEC archive reads for missing documents with SEC_USER_AGENT")
    args = parser.parse_args()
    source, cache, html = args.source, args.cache, args.html
    book, page = output(json.loads(source.read_bytes()),Store(cache,live=args.fetch_missing))
    html.write_text(page,encoding="utf8")
    print(json.dumps(book,ensure_ascii=False,indent=2))
