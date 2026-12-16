"""Offline, pinned SEC replay. No sender or network mode."""
import json
import sys
from pathlib import Path
from contracts import timestamp
from filing_text import split_submission
from followup import extract, history
from listing_review import review
from note_lab import verify, field
from sources import document
from transport import Store, check, sha

PIN = "1695996a17c36032452e31ea0cb8b98d6c53a17e3516d025b3680e89bafe9cb3"
SPLIT = {"approved": {"scheduled","cancelled","trading"}, "scheduled":{"cancelled","trading"}}
NOTE = "JJ-Astor/2026-10-06/6750000"
LABEL = {"panel_extension":"최저 호가 기한", "exchange_restored":"최저 호가 회복",
         "closed_notice":"최저 호가 회복", "initial_window":"최저 호가 개선 기한",
         "amended":"Hawk 대출 만기 변경", "authorized":"병합 승인 한도"}


def transition(old, new):
    if new == old:
        return "repeat"
    if not old:
        return "review" if new == "cancelled" else "record"
    return "replace" if new in SPLIT.get(old,set()) else "review"


def make(d, topic, state, title, level="중요", **values):
    return dict(cik=d["cik"], symbol=d["symbol"], known=d["accepted"], source=d["acc"],
                url=d["meta"]["url"].rsplit("/",1)[0]+"/"+d["part"], topic=topic,
                state=state,title=title,level=level,values=values)


def mapped(k,d,t):
    # Hand-reviewed accession bindings for clauses not supported by followup.extract.
    if k in ("046738","055646"):
        changed = k=="055646"
        verify(t,["J.J. Astor & Co.", "October 6, 2026","$6,750,000","March 24, 2027",
                  "entered into an amendment" if changed else "issued a senior secured convertible note"])
        weekly = field(r"\$([\d,]+) per week" if changed else r"weekly installments of \$([\d,]+) each",t)
        yield make(d,NOTE,"amend" if changed else "issue",
                   "전환사채 조건 변경" if changed else "전환사채 발행","우선",
                   weekly_usd=weekly,face_usd="6,750,000")
        qty,strike = field(r"to purchase ([\d,]+) shares of the Company’s [Cc]ommon [Ss]tock .{0,55}?at an exercise price of \$([.\d]+) per share",t)
        if changed:
            verify(t,["all prior outstanding warrants held by the Lender","are cancelled, and deemed null and void"])
            yield make(d,NOTE+"/warrant/Oct","cancel","해당 대주 보유 종전 워런트 취소","우선")
        yield make(d,NOTE+"/warrant/"+("Dec" if changed else "Oct"),"issue","워런트 신규 발행","우선",
                   shares=qty,strike_usd=strike)
    if k=="013841":
        verify(t,["November 6, 2026","Initial Note was issued and sold on the Execution Date",
                  "Second Note will be issued","provided that the Additional Investment Right is exercised"])
        principal=field(r"\$([\d,.]+) principal amount of convertible promissory note \(the “Initial Note”",t)
        yield make(d,"2026-11-06/NPA/initial","issue","최초 전환사채 발행","우선",face_usd=principal)
        yield make(d,"2026-11-06/NPA/later","review","후속·선택 발행분 미확정","검토")
    if k=="052414":
        verify(t,["Stockholders approved one or more amendments","1-for-2 and 1-for-100",
                  "in the aggregate not more than 1-for-1,000","authority of the board of directors to abandon"])
        yield make(d,"split/Nov","approved","병합 권한 승인 · 비율 미확정",limit="2~100",aggregate=1000)
    if k=="113069":
        verify(t,["approved and authorized","October 23, 2026","began trading","twenty (20)-for-one"])
        yield make(d,"split/Oct","trading","병합 후 거래 개시 확인","우선",ratio=20,effective="2026-10-23")
    if k=="121855":
        verify(t,["November 23, 2026","will effect a reverse stock split","thirty-for-one"])
        yield make(d,"split/Nov","scheduled","병합 일정 공시","우선",ratio=30,effective="2026-11-23")
    if k=="123926":
        verify(t,["will be effective","November 30, 2026","one (1) share for one hundred (100) shares"])
        yield make(d,"split/Nov","scheduled","병합 일정 공시","우선",ratio=100,effective="2026-11-30")


def dispatch(items, seen=()):
    sent=set(seen)
    out, held, skipped, current = [], [], [], {}
    for x in sorted(items,key=lambda v:(timestamp(v["known"]),v["source"])):
        key=(x["cik"],x["topic"])
        old=current.get(key)
        state=x["state"]
        if state=="review":
            held.append(x)
            continue
        if x["topic"].startswith("split/"):
            decision=transition(old and old["state"],state)
            if decision=="review" or (decision=="repeat" and old["values"]!=x["values"]):
                held.append(x)
                continue
        if state in ("amend","cancel") and (not old or old["state"] not in ("issue","amend")):
            held.append(x)
            continue
        if old and old["state"]==state and old["values"]==x["values"]:
            skipped.append(x["source"])
            continue
        if old and state=="issue":
            held.append(x)
            continue
        current[key]=x
        ident=sha(json.dumps([*key,x["source"],state,x["values"]],sort_keys=True).encode())
        if ident in sent:
            skipped.append(x["source"])
            continue
        sent.add(ident)
        out.append(dict(**x,id=ident,prior=old and old["source"],before=old and old["values"]))
    return dict(alerts=out,held=held,skipped=skipped,seen=sorted(sent))


def run(raw,cut,seen=()):
    check(sha(raw)==PIN,"manifest")
    cfg=json.loads(raw)
    check(timestamp(cut)<=timestamp(cfg["asof"]+"T23:59:59Z"),"end")
    store=Store("rawD10")
    docs, events, items, listing = {}, [], [], []
    for k,d in cfg["docs"].items():
        if timestamp(d["accepted"])>timestamp(cut):
            continue
        key,url=document(d["cik"],d["acc"])
        data=store.request(key,url)
        check(store.used[key]==d["meta"] and timestamp(d["accepted"])<=timestamp(d["meta"]["received"])
              <=timestamp(cfg["cutoff"]),"source")
        [(p,_,t)]=[a for a in split_submission(data,d["cik"],d["acc"],d["form"],d["primary"]) if a[0]["main"]]
        check(p["name"]==d["part"] and not p["name_conflict"] and t,"identity")
        docs[d["acc"]]=d
        events.extend(extract(d,t))
        items.extend(mapped(k,d,t))
    h=history(events,cut)
    repeats=[]
    for r in h["audit"]:
        d=docs[r["source"]]
        s=r["state"]
        if r["action"] in ("repeat","historical"):
            repeats.append(r["source"])
            continue
        if r["action"] in ("review","conflict") or (r["cik"],r["topic"]) in h["blocked"]:
            items.append(make(d,r["topic"],"review",{"issuer_claim":"회사 자체 회복 판단","conditional":"조건부 만기",
                "pending":"패널 결정 대기","possible_only":"추가 연장 가능성"}.get(s,"상충 기록"),"검토"))
            continue
        if r["topic"]=="nasdaq.bid":
            listing.append(dict(cik=r["cik"],symbol=r["symbol"],market="Nasdaq",rule="bid",known=r["known"],
                                source=r["source"],deadline=r["due"],status="notice" if r["due"] else "closed"))
        items.append(make(d,"split/Oct" if s=="authorized" else r["topic"],
                          "approved" if s=="authorized" else s,LABEL[s],
                          "우선" if r["action"]=="replace" else "중요",
                          due=r["due"],limit=r["limit"],approval_effective=r["effective"]))
    result=dispatch(items,seen)
    result["skipped"].extend(repeats)
    return dict(cutoff=cut,simulation=True,delivered=0,filings=len(docs),bid=review(listing,cut),**result)


if __name__=="__main__":
    print(json.dumps(run(Path("inputD10.json").read_bytes(),sys.argv[1]),indent=2,sort_keys=True,ensure_ascii=False))
