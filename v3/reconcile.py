"""SEC recent-list reconciliation, independent of live alert delivery."""
import argparse
from contextlib import closing
from datetime import date
import json
from pathlib import Path
import re
import sqlite3
from zoneinfo import ZoneInfo

from contracts import timestamp
from filing_text import split_submission
from ingest import filings
from sources import document, SEC, seeds
from transport import Store, check, sha

SCHEMA = """
CREATE TABLE IF NOT EXISTS sec_objects(
 cik TEXT, acc TEXT, digest TEXT, body BLOB, received TEXT,
 PRIMARY KEY(cik,acc));
CREATE TABLE IF NOT EXISTS sec_checks(
 seq INTEGER PRIMARY KEY, cik TEXT, start TEXT, end TEXT,
 ok INTEGER, result TEXT);
"""
ERRORS=(OSError,ValueError,TypeError,KeyError,IndexError,AttributeError)


def category(form):
    if form.endswith("/A") or form in {"POS AM","POS EX","POS462B"}:
        return "amendment"
    if form in {"RW","AW"}:
        return "withdrawal_request"
    if form=="EFFECT":
        return "effectiveness"
    return "filing"


def select(store,row,start,end):
    c=row["cik"]
    key="sub_"+c
    feed=json.loads(store.request(key,SEC+"/submissions/CIK"+c+".json"))
    receipt=store.used[key]
    check(feed["cik"]==c and (row["symbol"],row["venue"]) in
          zip(feed["tickers"],feed["exchanges"]), "identity changed")
    check(timestamp(receipt["received"]).astimezone(ZoneInfo("America/New_York")).date()
          > date.fromisoformat(end),"open filing day")
    part=feed["filings"]
    rows=filings(part["recent"],c,key,receipt["received"])
    check(rows and isinstance(part["files"],list),"missing recent filings")
    check(all(f["filingTo"]<start for f in part["files"]),"archive overlaps window")
    return receipt,sorted((v for v in rows.values() if start<=v[3]<=end),key=lambda v:v[1])


def corroborate(page,c,acc,form,primary,other):
    check("EDGAR Filing Documents for "+acc in page,"detail identity")
    prefix=f"/Archives/edgar/data/{int(c)}/{acc.replace('-','')}/"
    def matches(seq,name,kind):
        return any(re.match(r'\s*<td scope="row">'+str(seq)+r'</td>',r)
                   and prefix+name+'"' in r and '<td scope="row">'+kind+'</td>' in r
                   for r in re.findall(r"<tr\b[^>]*>(.*?)</tr>",page,re.S))
    check(matches(1,primary,form) and other["kind"].startswith("EX-")
          and matches(other["sequence"],other["name"],other["kind"]),"unresolved primary")


def validate(raw,entry,store):
    c,acc,form,day,at,name,*_=entry
    check(name,"missing primary")
    header=raw.partition(b"<DOCUMENT>")[0]
    eastern=timestamp(at).astimezone(ZoneInfo("America/New_York")).strftime("%Y%m%d%H%M%S")
    check(re.search(rb"<ACCEPTANCE-DATETIME>"+eastern.encode()+rb"\s",header),"acceptance mismatch")
    for label,value in [("CONFORMED SUBMISSION TYPE",form),("FILED AS OF DATE",day.replace("-",""))]:
        check(re.search(label.encode()+rb":\s*"+re.escape(value.encode())+rb"\s*\r?\n",header),"submission header")
    parts=[p for p,_,_ in split_submission(raw,c,acc,form,name)]
    [main]=[p for p in parts if p["main"]]
    check(main["size"]>0,"empty primary")
    evidence=None
    if main["name_conflict"]:
        [other]=[p for p in parts if p["name"]==Path(name).name]
        key="idx_"+acc
        url=document(c,acc)[1].rsplit("/",1)[0]+"/"+acc+"-index.html"
        corroborate(store.request(key,url).decode(),c,acc,form,main["name"],other)
        evidence=store.used[key]
    return dict(form=form,category=category(form),filed=day,accepted=at,listed=name,
                primary=main["name"],detail=evidence,parts=len(parts))


def obtain(db,entry,store):
    c,acc=entry[:2]
    key,url=document(c,acc)
    old=db.execute("SELECT digest,body,received FROM sec_objects WHERE cik=? AND acc=?",(c,acc)).fetchone()
    if old and sha(old[1])==old[0]:
        digest,raw,received=old
        action="cached"
    else:
        raw=store.request(key,url)
        digest=sha(raw)
        received=store.used[key]["received"]
        check(not old or digest==old[0],"replacement differs")
        action="repaired" if old else "acquired"
    check(timestamp(received)>=timestamp(entry[4]),"premature receipt")
    info=validate(raw,entry,store)
    if action!="cached":
        db.execute("INSERT OR REPLACE INTO sec_objects VALUES (?,?,?,?,?)",(c,acc,digest,raw,received))
    return dict(info,source=acc,url=url,sha256=digest,received=received,action=action)


def reconcile(db,store,row,start,end):
    c=row["cik"]
    scope=(c,start,end)
    with db:
        db.execute("BEGIN IMMEDIATE")
        last=db.execute("SELECT result FROM sec_checks WHERE cik=? AND start=? AND end=? AND ok=1 ORDER BY seq DESC LIMIT 1",scope).fetchone()
        prev=json.loads(last[0]) if last else {}
        r=dict(symbol=row["symbol"],cik=c,documents=[],errors=[],expected=None,
               last_success=prev.get("last_success"),status="incomplete")
        try:
            receipt,entries=select(store,row,start,end)
            r.update(index=receipt,expected=len(entries))
            if prev:
                check(timestamp(receipt["received"])>=timestamp(prev["index"]["received"]),"stale index")
                prior={d["source"] for d in prev["documents"]}
                check(not prior-{v[1] for v in entries},"previous filing disappeared")
            for item in entries:
                try:
                    r["documents"].append(obtain(db,item,store))
                except ERRORS as exc:
                    r["errors"].append(dict(source=item[1],reason=str(exc)))
            if not r["errors"]:
                times=[receipt["received"]]
                for d in r["documents"]:
                    times.append(d["received"])
                    if d["detail"]:
                        times.append(d["detail"]["received"])
                completed=max(times,key=timestamp)
                check(not prev or timestamp(completed)>=timestamp(prev["last_success"]),"stale evidence")
                r.update(status="complete",last_success=completed)
        except ERRORS as exc:
            r["errors"].append(dict(source="index",reason=str(exc)))
        db.execute("INSERT INTO sec_checks(cik,start,end,ok,result) VALUES (?,?,?,?,?)",
                   (*scope,int(r["status"]=="complete"),json.dumps(r,sort_keys=True)))
    return r


def run(path,store,start,end,universe=None):
    check(date.fromisoformat(start).isoformat()==start and date.fromisoformat(end).isoformat()==end and start<=end,"window")
    with closing(sqlite3.connect(path,timeout=90)) as db:
        db.executescript(SCHEMA)
        reports=[reconcile(db,store,s,start,end) for s in (seeds() if universe is None else universe)]
    return dict(start=start,end=end,issuers=reports,
                complete=sum(x["status"]=="complete" for x in reports),
                verified=sum(len(x["documents"]) for x in reports))


if __name__=="__main__":
    p=argparse.ArgumentParser()
    for field in ("db","capture","start","end"):
        p.add_argument(field)
    p.add_argument("--live",action="store_true")
    a=p.parse_args()
    if a.live:
        Path(a.capture).mkdir(parents=True,exist_ok=False)
    result=run(a.db,Store(a.capture,live=a.live),a.start,a.end)
    print(json.dumps(result,indent=2,sort_keys=True))
    raise SystemExit(0 if result["complete"]==len(result["issuers"]) else 2)
