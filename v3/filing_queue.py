"""Consume the latest successful D12 scope. No scheduler or external delivery."""
import json
import sqlite3
import sys
import re
from contextlib import closing
from datetime import date, datetime
from pathlib import Path
from urllib.parse import quote
from contracts import timestamp
from filing_text import split_submission, effect_fields
from sources import seeds,document
from transport import check,sha,encode

VERSION="d13.1"
SCHEMA="""
CREATE TABLE IF NOT EXISTS analysis(
 id TEXT PRIMARY KEY, cik TEXT, acc TEXT, digest TEXT, engine TEXT,
 attempts INTEGER DEFAULT 0, status TEXT DEFAULT 'queued', error TEXT, result TEXT);
CREATE TABLE IF NOT EXISTS candidates(
 id TEXT PRIMARY KEY, job TEXT UNIQUE, payload TEXT);
"""
# Every pattern in a rule must match the same primary document. No keyword-only alerts.
RULES=[
 ("4","award","임원·이사 주식 보상",r"<transactionCode>A</transactionCode>",r"award of (?P<rsu>[0-9,]+) RSUs granted",r"<rptOwnerName>(?P<owner>[^<]+)</rptOwnerName>"),
 ("6-K","split","주총 병합 승인",r"ratio of twenty \(20\) to one \(1\)",r"Share Consolidation, was duly passed"),
 ("DEF 14A","proposal","병합 안건 상정",r"to effect a reverse stock split",r"not less than one-for-two and not more than one-for-ten"),
 ("DEF 14A","repricing","워런트 재가격 안건",r"the repricing of certain warrants",r"up to (?P<shares>[0-9,]+) shares of the Company’s Common Stock issuable upon the exercise of Series A Common Warrants"),
 ("6-K","note","전환사채 주식 수 한도 삭제",r"senior secured convertible note",r"the removal of the Share Cap",r"cash amount equal to",r"conversion floor price of \$(?P<floor>[0-9.]+) ",r"addition of a true-up mechanism"),
 ("6-K","closed","직접공모 종결 · 워런트 리셋",r"the Company closed the Offering and issued \(i\) (?P<issued>[0-9,]+) Class A",r"Common Warrants initially exercisable for an aggregate of (?P<shares>[0-9,]+)",r"initial exercise price of \$(?P<strike>[0-9.]+) per share",r"On the fifth trading day after issuance",r"75% of the lowest daily volume-weighted average price .{1,65}?and \$(?P<floor>[0-9.]+), with a corresponding adjustment",r"aggregate exercise price is unchanged",r"alternative cashless exercise for (?P<factor>[0-9.]+) times"),
 ("424B5","ceiling","워런트 최대 발행 시나리오",r"up to (?P<cash>[0-9,]+) shares upon cash exercise following a reset to the \$(?P<floor>[0-9.]+) floor price",r"Up to (?P<maximum>[0-9,]+) Class A Ordinary Shares Issuable upon Exercise of the Common Warrants \(Assuming a Reset to the Floor Price and Alternative Cashless Exercise in Full\)"),
 ("S-1","resale","재판매 등록서 제출",r"relates to the offer and resale of up to an aggregate of (?P<shares>[0-9,]+) shares",r"selling stockholders"),
 ("6-K","placement","사모 발행 종결",r"completed a private placement",r"issued an aggregate of (?P<issued>[0-9,]+) Class A ordinary shares",r"subscription price of US\$(?P<price>[0-9.]+) per Class A"),
 ("POS AM","deregister","미매각 증권 등록 해제 신청",r"EXPLANATORY NOTE: DEREGISTRATION OF SECURITIES",r"solely to deregister unsold securities",r"File No. (?P<file>333-[0-9]+)"),
 ("RW","withdraw","재판매 등록 철회 신청",r"applies for the withdrawal",r"terminated its equity line of credit arrangements",r"Registration Statement has not been declared effective"),
 ("SC TO-I/A","exhibits","교환 제안 첨부자료 추가",r"being filed solely to add Exhibits",r"information in the Schedule TO remains unchanged"),
 ("6-K","adjourn","임시주총 연기",r"EGM was adjourned until",r"\(local time\) or (?P<meeting>[0-9]+:[0-9]+ p.m. on [A-Za-z]+ [0-9]+, 20[0-9]{2}) \(Eastern Time\)",r"without any business being conducted",r"submitting their votes before (?P<vote>[0-9]+:[0-9]+ p\.m\. on [A-Za-z]+ [0-9]+, 20[0-9]{2}) \(Eastern Time\)"),
 ("6-K","capital","자본금 감소 결의",r"shareholders of the Company passed the following resolution",r"capital reduction supported by a solvency statement"),
 ("6-K","par","액면가 인하 승인",r"shareholders approved as a special resolution the reduction",r"reducing the par value"),
 ("6-K","officer","재무책임자 사임 공시",r"Resignation of Chief Financial Officer",r"his resignation as Chief Financial Officer"),
 ("3/A","ownership","최초 보유 보고 수정",r"<documentType>3/A</documentType>",r"<rptOwnerName>(?P<owner>[^<]+)</rptOwnerName>"),
 ("SCHEDULE 13G/A","holding","대량 보유 보고 변경",r"<classPercent>(?P<pct>[0-9.]+)%?</classPercent>",r"<reportingPersonName>(?P<owner>[^<]+)</reportingPersonName>"),
 ("SCHEDULE 13D/A","group","복수 보고자 지분 변경 서류",r"<reportingPersonName>[^<]+</reportingPersonName>.{1,50000}?<reportingPersonName>"),
]
PRIORITY={"split","note","closed","ceiling","resale","placement","withdraw","effect"}
HOLD={"ownership","holding","group","unmapped"}


def classify(form,text):
    found=[]
    for expected,kind,title,*patterns in RULES:
        if expected!=form:
            continue
        values={}
        evidence=[]
        for expr in patterns:
            hits=list(re.finditer(expr,text,re.S))
            if not hits or len({tuple(m.groups()) for m in hits})!=1:
                break
            m=hits[0]
            values.update(m.groupdict())
            evidence.append(list(m.span()))
        else:
            found.append((kind,title,values,evidence))
    if len(found)!=1:
        return "unmapped","추가 검토 필요",{},[]
    return found[0]


def analyze(d,raw):
    a=d["source"]
    check(sha(raw)==d["sha256"],"body hash")
    [(p,b,t)]=[part for part in split_submission(raw,d["cik"],a,d["form"],d["primary"]) if part[0]["main"]]
    check(not p["name_conflict"] and b,"identity")
    text=t or b.decode("utf-8")
    if d["form"]=="EFFECT":
        [n]=re.findall(r"<fileNumber>(333-[0-9]+)</fileNumber>",text)
        val=effect_fields(b,d["cik"],n)
        kind,title,v,e="effect","등록 효력 통지",dict(file=n,base=val["form"],day=val["effective_date"]),[]
    else:
        kind,title,v,e=classify(d["form"],text)
    if kind=="adjourn":
        for field in ("meeting","vote"):
            v[field]=datetime.strptime(v[field].replace("p.m.","PM"),"%I:%M %p on %B %d, %Y").strftime("%Y-%m-%d %H:%M ET")
    check(all(len(x)<=140 for x in v.values()),"invalid field")
    link=document(d["cik"],a)[1].rsplit("/",1)[0]+"/"+quote(p["name"],safe="")
    return dict(symbol=d["symbol"],cik=d["cik"],source=a,known=d["accepted"],filed=d["filed"],
                category=d["category"],form=d["form"],url=link,kind=kind,title=title,values=v,
                evidence=e,text_hash=sha(text.encode()),digest=d["sha256"],
                level="검토" if kind in HOLD else "우선" if kind in PRIORITY else "일반")


def version():
    return VERSION+"-"+sha(Path(__file__).read_bytes()+Path(__file__).with_name("briefs.tsv").read_bytes())


def batch(db,start,end,universe=None,worker=analyze,limit=3):
    check(date.fromisoformat(start)<=date.fromisoformat(end) and 1<=limit<=10,"scope")
    db.executescript(SCHEMA)
    engine=version()
    jobs={}
    blocked=[]
    with db:
        db.execute("BEGIN IMMEDIATE")
        for s in seeds() if universe is None else universe:
            c=s["cik"]
            last=db.execute("SELECT ok,result,seq FROM sec_checks WHERE cik=? AND start=? AND end=? ORDER BY seq DESC LIMIT 1",(c,start,end)).fetchone()
            if not last or not last[0]:
                blocked.append(s["symbol"])
                continue
            r=json.loads(last[1])
            check(r["cik"]==c and r["symbol"]==s["symbol"] and r["status"]=="complete"
                  and r["expected"]==len(r["documents"]),"inconsistent scope")
            for d in r["documents"]:
                check(start<=d["filed"]<=end and timestamp(d["accepted"])<=timestamp(r["last_success"]),"dates")
                jid=sha(encode([engine,c,d["source"],d["sha256"],d["form"],d["primary"]]))
                check(jid not in jobs,"duplicate")
                jobs[jid]=dict(d,cik=c,symbol=s["symbol"],seq=last[2])
                db.execute("INSERT OR IGNORE INTO analysis(id,cik,acc,digest,engine) VALUES(?,?,?,?,?)",
                           (jid,c,d["source"],d["sha256"],engine))
    rows,failed,new=[],[],[]
    processed=0
    for jid,d in sorted(jobs.items(),key=lambda z:(timestamp(z[1]["accepted"]),z[1]["source"])):
        with db:
            db.execute("BEGIN IMMEDIATE")
            latest=db.execute("SELECT seq FROM sec_checks WHERE cik=? AND start=? AND end=? ORDER BY seq DESC LIMIT 1",(d["cik"],start,end)).fetchone()
            check(latest and latest[0]==d["seq"],"inventory changed, restart")
            status,count,data=db.execute("SELECT status,attempts,result FROM analysis WHERE id=?",(jid,)).fetchone()
            if status=="done":
                rows.append(json.loads(data))
                continue
            if count>=limit:
                failed.append(d["source"])
                continue
            try:
                obj=db.execute("SELECT body FROM sec_objects WHERE cik=? AND acc=? AND digest=?",
                               (d["cik"],d["source"],d["sha256"])).fetchone()
                check(obj,"missing object")
                row=worker(d,obj[0])
            except (OSError,ValueError,KeyError,IndexError,TypeError) as exc:
                db.execute("UPDATE analysis SET attempts=attempts+1,status=?,error=? WHERE id=?",
                           ("held" if count+1>=limit else "retry",str(exc)[:200],jid))
                failed.append(d["source"])
                continue
            payload=json.dumps(row,sort_keys=True,ensure_ascii=False)
            db.execute("UPDATE analysis SET attempts=attempts+1,status='done',error=NULL,result=? WHERE id=?",(payload,jid))
            processed+=1
            rows.append(row)
            if row["level"]=="우선":
                ident=sha(encode([row["cik"],row["source"],row["digest"],row["kind"]]))
                if db.execute("INSERT OR IGNORE INTO candidates VALUES(?,?,?)",(ident,jid,payload)).rowcount:
                    new.append(row["source"])
    latest={}
    for row in rows:
        group=latest.setdefault(row["symbol"],{})
        group.setdefault(row["kind"],[]).insert(0,row["source"])
    return dict(start=start,end=end,engine=engine,blocked=blocked,failed=failed,new_candidates=new,
                issuer_timeline=latest,
                processed=processed,queued=len(jobs),reports=rows,delivered=0)


if __name__=="__main__":
    with closing(sqlite3.connect(Path(sys.argv[1]).resolve().as_uri()+"?mode=rw",uri=True,timeout=60)) as db:
        result=batch(db,*sys.argv[2:4])
    print(json.dumps(result,indent=2,sort_keys=True,ensure_ascii=False))
    sys.exit(2 if result["blocked"] or result["failed"] else 0)
