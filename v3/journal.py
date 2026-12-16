"""Durable offline replay. No delivery, no network, no live checkpoint."""
import json
import re
import sqlite3
import subprocess
import sys
from contextlib import closing
from datetime import date
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

from alert_replay import PIN, dispatch, make
from contracts import timestamp
from filing_text import split_submission
from sources import document
from transport import Store, check, sha

EXTRA = "73b2c8ebd061d4731f6dcb420fe938ad6f79962487a737531470197b8e607416"
SCHEMA = """
CREATE TABLE IF NOT EXISTS captures(acc TEXT PRIMARY KEY, body BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS history(id TEXT PRIMARY KEY, payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS runs(seq INTEGER PRIMARY KEY, cutoff TEXT NOT NULL, result TEXT NOT NULL);
"""
RULES = (
    ("046619","049880","offering.net","공모 순유입액", "received net proceeds of", "net proceeds of"),
    ("054034","054135","games.cost","게임 매입 대금","for a total consideration of","a total consideration of"),
)
AMOUNT = r"(?:approximately )?\$(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?(?: million)?(?=[ ,.]|$)"


def money(raw):
    m = re.fullmatch(r"(approximately )?\$([0-9,]+(?:\.[0-9]+)?)( million)?",raw)
    check(m is not None,"amount format")
    amount = Decimal(m[2].replace(",","")) * (1000000 if m[3] else 1)
    check(amount==int(amount) and amount>0,"amount precision")
    return dict(usd=int(amount),approximate=bool(m[1]))


def pair(base, original, change, amended, rule):
    a,b,topic,label,first,second=rule
    check(base["form"]=="6-K" and base["acc"].endswith("-"+a),"original identity")
    [prior]=re.findall(re.escape(first)+" ("+AMOUNT+r")(?=, |\. |$)",original)
    value=money(prior)
    yield make(base,topic,"issue",label+" 최초 보고",**value)
    if not change:
        return
    check(change["cik"]==base["cik"] and change["form"]=="6-K/A" and
          change["acc"].endswith("-"+b) and timestamp(base["accepted"])<timestamp(change["accepted"]),"lineage")
    day=date.fromisoformat(base["filed"])
    link=f"Form 6-K filed on {day:%B} {day.day}, {day.year} "
    check(link in amended and "All other information in the Original 6-K remains unchanged" in amended,"scope")
    [(old,new)]=re.findall("incorrectly stated "+re.escape(second)+" ("+AMOUNT+") instead of ("+AMOUNT+r")\. All other",amended)
    updated=money(new)
    check(value==money(old) and updated!=value,"reported prior mismatch")
    yield make(change,topic,"amend",label+" 정정","우선",**updated)


def plan(cut):
    out={}
    for stage,digest in [("D10",PIN),("D11",EXTRA)]:
        raw=Path("input"+stage+".json").read_bytes()
        check(sha(raw)==digest,"manifest")
        cfg=json.loads(raw)
        check(timestamp(cut)<=timestamp(cfg["asof"]+"T23:59:59Z"),"sample cutoff")
        for k,d in cfg["docs"].items():
            if timestamp(d["accepted"])<=timestamp(cut):
                check(k not in out and timestamp(d["accepted"])<=timestamp(d["meta"]["received"])
                      <=timestamp(cfg["cutoff"]),"source date")
                out[k]=(stage,d)
    return out


def collect(db,expected):
    gaps=[]
    for stage,d in expected.values():
        acc=d["acc"]
        stored=db.execute("SELECT body FROM captures WHERE acc=?",(acc,)).fetchone()
        if stored:
            check(sha(stored[0])==d["meta"]["sha256"],"cache integrity")
            continue
        key,url=document(d["cik"],acc)
        store=Store("raw"+stage)
        try:
            data=store.request(key,url)
            check(store.used[key]==d["meta"],"receipt mismatch")
        except (OSError,ValueError,KeyError,TypeError) as exc:
            gaps.append(dict(source=acc,form=d["form"],url=url,reason=str(exc)))
            continue
        db.execute("INSERT INTO captures VALUES (?,?)",(acc,data))
    return gaps


def rebuild(db,expected,cut):
    texts={}
    with TemporaryDirectory() as tmp:
        root=Path(tmp)
        manifest=Path("inputD10.json").read_bytes()
        check(sha(manifest)==PIN,"baseline")
        (root/"inputD10.json").write_bytes(manifest)
        for folder in ("records","raw"):
            (root/"rawD10"/folder).mkdir(parents=True)
        for k,(stage,d) in expected.items():
            data=db.execute("SELECT body FROM captures WHERE acc=?",(d["acc"],)).fetchone()[0]
            if stage=="D10":
                key,_=document(d["cik"],d["acc"])
                (root/"rawD10/raw"/sha(data)).write_bytes(data)
                (root/"rawD10/records"/(key+".json")).write_text(json.dumps(d["meta"]))
            else:
                [(p,_,t)]=[x for x in split_submission(data,d["cik"],d["acc"],d["form"],d["primary"]) if x[0]["main"]]
                check(p["name"]==d["part"] and not p["name_conflict"] and t,"primary")
                texts[k]=t
        engine=Path(__file__).resolve().with_name("alert_replay.py")
        base=json.loads(subprocess.check_output([sys.executable,"-B",str(engine),cut],cwd=root))
    extra=[]
    for rule in RULES:
        a,b=rule[:2]
        check(b not in texts or a in texts,"orphan")
        if a in texts:
            extra.extend(pair(expected[a][1],texts[a],expected[b][1] if b in texts else None,texts.get(b),rule))
    changes=dispatch(extra)
    check(not changes["held"] and not changes["skipped"],"unexpected change")
    return sorted(base["alerts"]+changes["alerts"],key=lambda r:(timestamp(r["known"]),r["source"])),base


def publish(db,rows):
    known=dict(db.execute("SELECT id,payload FROM history"))
    ids=set()
    latest={}
    for r in rows:
        ident=r["id"]
        check(ident not in ids,"duplicate identity")
        ids.add(ident)
        key=(r["cik"],r["topic"])
        prior=latest.get(key)
        check(r["prior"]==(prior and prior["source"]) and r["before"]==(prior and prior["values"]),"broken revision")
        latest[key]=r
        payload=json.dumps(r,sort_keys=True)
        if ident in known:
            check(known[ident]==payload,"history mutation")
        else:
            db.execute("INSERT INTO history VALUES (?,?)",(ident,payload))
    check(set(known)<=ids,"history regression")
    current=list(latest.values())
    return dict(history_count=len(ids),new_records=len(ids)-len(known),current=current,
                candidates=[r for r in current if r["id"] not in known])


def sync(path,cut):
    expected=plan(cut)
    with closing(sqlite3.connect(path,timeout=30)) as db:
        db.executescript(SCHEMA)
        db.execute("PRAGMA synchronous=FULL")
        with db:
            db.execute("BEGIN IMMEDIATE")
            last=db.execute("SELECT cutoff FROM runs ORDER BY seq DESC LIMIT 1").fetchone()
            check(not last or timestamp(cut)>=timestamp(last[0]),"use separate DB for earlier snapshots")
            missing=collect(db,expected)
            result=dict(cutoff=cut,expected=len(expected),missing=missing,simulation=True,delivered=0,
                        status="incomplete",candidates=[])
            if not missing:
                rows,base=rebuild(db,expected,cut)
                result.update(publish(db,rows),status="ready",held=base["held"],bid=base["bid"])
            db.execute("INSERT INTO runs(cutoff,result) VALUES (?,?)",(cut,json.dumps(result,sort_keys=True)))
    return result


if __name__=="__main__":
    result=sync(sys.argv[1],sys.argv[2])
    print(json.dumps(result,ensure_ascii=False,sort_keys=True,indent=2))
    sys.exit(0 if result["status"]=="ready" else 2)
