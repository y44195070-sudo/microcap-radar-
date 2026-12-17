"""Merge fully verified SEC refreshes into an immutable analysis snapshot."""
import argparse
from collections import defaultdict
from datetime import datetime
from decimal import Decimal
from pathlib import Path
import json
import re
from urllib.parse import quote

from contracts import timestamp
from filing_queue import analyze,version
from filing_text import split_submission,effect_fields
from queue_ui import render
from sec_refresh import collect,stamp
from transport import Store,check,sha,encode,atomic

COPY={
 "trust":("신탁이 보유한 B주를 1대 1로 A주로 전환해 WePoints 교환 대상자에게 이전하는 예비 등록입니다.",
 "등록 효력과 실제 교환 물량을 따로 확인하세요.","유통 가능한 A주가 늘 수 있습니다. 회사는 이전 대금을 받지 않습니다.",
 "수수료 표의 가격은 수수료 산정용입니다. 등록 상한을 발행·매도 실적으로 더하지 않습니다."),
 "withdraw_vote":("비공개 자금조달 및 D종 우선주 관련 5~7번 안건은 표결에서 제외됩니다.",
 "남은 안건은 주총 결과를 확인하세요.","4번 병합과 8번 ELOC 안건은 유지됩니다.",
 "철회만으로 계약 취소나 재판매 등록 철회를 확정할 수 없습니다."),
 "restored":("나스닥의 최저 호가 요건을 회복했다는 통지입니다.","해당 미달 사안은 종결됐습니다.",
 "다른 상장 요건 충족 여부는 별도입니다.","종가 기준을 다시 벗어나는지 확인하세요."),
 "suspension":("회사 공시에 기재된 SEC 거래정지 기간입니다. 미국 동부 시각 기준입니다.",
 "정지 종료 후 실제 거래 재개 여부를 확인하세요.","공시에는 시세조작 가능성과 회사의 관여 부인 입장이 함께 기재됐습니다.",
 "기간 종료만으로 거래 재개를 단정하지 않습니다."),
 "cancel_effect":("동일 등록번호와 원접수번호를 대조한 미매각 증권 등록 해제 관련 효력 통지입니다.",
 "다른 등록서와 별도 계약도 확인해야 합니다.","기존 발행주식의 소각이나 전체 희석 위험 해소를 의미하지 않습니다.",
 "다른 등록 건의 철회 신청이나 신규 발행 승인으로 집계하지 않습니다."),
 "pending_effect":("효력 통지에 연결된 원접수번호를 찾았습니다.","원공시 확인이 필요합니다.",
 "기초 등록서의 목적을 확인하지 못했습니다.","공급 증가 또는 감소 판단을 보류합니다.")
}
DAY=r"([A-Za-z]+ \d{1,2}, 20\d\d)"
NUM=r"([0-9,]+)"


def hit(text,expr):
    hits=list(re.finditer(expr,text))
    check(len(hits)==1,"ambiguous evidence")
    return hits[0]


def trust(text,fees):
    matches=list(re.finditer("by the WeShop Community Trust of up to "+NUM+" Class A ordinary shares",text))
    check(len({m[1] for m in matches})==1,"conflicting registration size")
    a=matches[0]
    b=hit(fees,r"Other "+NUM+r" \$ ([0-9.]+) \$ ([0-9,.]+) ")
    check("Subject to Completion" in text and "one-for-one basis upon transfer" in text
          and "we will not receive any proceeds from the transfer" in text
          and "redemption of their WePoints" in text
          and "Estimated solely for the purpose of calculating the registration fee" in fees
          and a[1]==b[1] and int(a[1].replace(",",""))*Decimal(b[2])==Decimal(b[3].replace(",","")),
          "registration terms")
    return dict(registered=a[1],ratio="B 1주 → A 1주"),a


def halt(text):
    time=r"(\d{1,2}:\d\d [AP]M) ET on "+DAY
    m=hit(text,"suspending trading in the Company’s securities for the period from "+time+", through "+time)
    dates=[datetime.strptime(m[i]+" "+m[i+1],"%I:%M %p %B %d, %Y") for i in (1,3)]
    check(dates[0]<dates[1] and "Section 12(k)" in text and "potential manipulation" in text
          and "Company has not authorized" in text,"suspension")
    return dict(zip(("start_et","end_et"),[d.isoformat(" ",timespec="minutes") for d in dates])),m


def classify(form,t,exhibit):
    if form=="F-3":
        v,m=trust(t,exhibit("EX-FILING FEES"))
        return "trust","신탁 보유 B주 전환 · 보상용 A주 등록 신청",v,m
    if form=="6-K" and "suspending trading" in t:
        v,m=halt(t)
        return "suspension","SEC 거래정지 기간 공시",v,m
    if form=="6-K":
        m=hit(t,"In a letter dated "+DAY+", Nasdaq notified the Company that it had regained compliance with the Minimum Bid Price Requirement")
        check("10 consecutive business days" in t and "this matter is now closed" in t,"listing")
        return "restored","나스닥 1달러 호가 요건 회복",dict(letter=m[1],days="10일"),m
    if form=="DEFA14A":
        m=hit(t,"Proposal Nos. 5, 6 and 7 will not be presented or voted upon")
        check(all(x in t for x in ("does not affect Proposal Nos. 1, 2, 3, 4, 8 and 9",
              "Proposal No. 4 (the Reverse Stock Split Proposal)","Proposal No. 8 (the ELOC Proposal)",
              "Series D Exchange Proposal","Private Financing Issuance Proposal")),"vote scope")
        return "withdraw_vote","일부 발행 안건 철회 · 병합과 ELOC 표결 유지",dict(withdrawn="5 · 6 · 7",remaining_items="1 · 2 · 3 · 4 · 8 · 9"),m
    if form=="SC TO-I/A":
        m=hit(t,r"being filed solely to add Exhibit \(a\)\(5\)\(H\) to Item 12")
        check("information in the Schedule TO remains unchanged" in t and
              "Exhibit (a)(5)(H)" in exhibit("EX-99.(A)(5)(H)"),"tender exhibit")
        return "exhibits","교환 제안 첨부자료 추가",dict(attachment="(a)(5)(H)"),m
    raise ValueError("unmapped")


def enrich(d,raw,index):
    r=analyze(dict(d,sha256=d["digest"]),raw)
    if r["kind"] not in {"effect","unmapped"}:
        return r
    docs=list(split_submission(raw,r["cik"],r["source"],r["form"],d["primary"]))
    [(p,b,t)]=[x for x in docs if x[0]["main"]]
    if r["kind"]=="effect":
        fields=effect_fields(b,r["cik"],r["values"]["file"])
        if fields.get("parent"):
            parent=fields["parent"]
            source=index.get((r["cik"],parent))
            ok=(source and source["kind"]=="deregister" and source["form"]=="POS AM"
                and source["values"]["file"]==r["values"]["file"]
                and timestamp(source["known"])<=timestamp(r["known"]))
            r["values"]["parent"]=parent
            r.update(kind="cancel_effect" if ok else "pending_effect",
                     title="미매각 증권 등록 해제 효력 통지" if ok else "원공시 확인 필요",
                     level="일반" if ok else "검토")
        return r
    extra={}
    def exhibit(kind):
        [(meta,_,txt)]=[x for x in docs if x[0]["kind"]==kind]
        check(re.fullmatch(r"[\w.-]+",meta["name"]),"exhibit path")
        extra.update(attachment_url=r["url"].rsplit("/",1)[0]+"/"+quote(meta["name"]),
                     attachment_hash=meta["sha256"])
        return txt
    try:
        kind,title,values,m=classify(r["form"],t,exhibit)
    except (ValueError,ArithmeticError):
        return r
    return dict(r,kind=kind,title=title,values=values,evidence=[list(m.span())],
                level="일반" if kind=="exhibits" else "우선",**extra)


def merge(previous,inventory,store):
    check(previous["engine"]==version() and not previous["failed"] and not previous["blocked"]
          and previous["queued"]==len(previous["reports"]),"invalid previous feed")
    check(inventory["complete"] and inventory["start"]<=previous["end"]<=inventory["end"],
          "incomplete or disjoint inventory")
    if previous.get("observed"):
        check(timestamp(inventory["last_index"])>=timestamp(previous["observed"]),"stale inventory")
    old={(r["cik"],r["source"]):r for r in previous["reports"]}
    check(len(old)==previous["queued"],"duplicate history")
    live={(d["cik"],d["source"]) for d in inventory["reports"]}
    check(len(live)==inventory["queued"]==len(inventory["reports"]),"duplicate inventory")
    check(all(k in live or r["filed"]<inventory["start"] for k,r in old.items()),"missing previous")
    index={k:dict(r,delta=False) for k,r in old.items() if k not in live}
    added=[]
    for d in sorted(inventory["reports"],key=lambda x:(timestamp(x["accepted"]),x["source"])):
        key=d["cik"],d["source"]
        prior=old.get(key)
        if prior:
            check(prior["digest"]==d["digest"] and prior["symbol"]==d["symbol"]
                  and prior["form"]==d["form"] and prior["filed"]==d["filed"]
                  and timestamp(prior["known"])==timestamp(d["accepted"]),"prior conflict")
        else:
            added.append(d["source"])
        raw=(store.root/"raw"/d["digest"]).read_bytes()
        row=enrich(d,raw,index)
        index[key]=dict(row,delta=not prior,provisional=d["provisional"])
    rows=sorted(index.values(),key=lambda r:(timestamp(r["known"]),r["source"]))
    timeline=defaultdict(lambda:defaultdict(list))
    for r in reversed(rows):
        timeline[r["symbol"]][r["kind"]].append(r["source"])
    return dict(engine=version(),start=previous["start"],end=inventory["end"],
                observed=inventory["last_index"],reports=rows,queued=len(rows),added=added,
                processed=len(live),blocked=[],failed=[],delivered=0,issuer_timeline=timeline,
                new_candidates=[r["source"] for r in rows if r["delta"] and r["level"]=="우선"],
                inventory_hash=sha(encode(inventory)))


def page(feed):
    html=render(json.loads(encode(feed)),COPY)
    header=(f'<p>목록 조회 종료 {stamp(feed["observed"])} KST · 추가 {len(feed["added"])}건'
            f' · 미분류 {sum(r["kind"]=="unmapped" for r in feed["reports"])}건<br>'
            '잠정 표시는 미국 제출일이 끝나기 전 조회한 공시입니다. 거래 재개 여부는 별도 확인이 필요합니다.</p>')
    return html.replace("<h1>공시 분석</h1>","<h1>공시 분석</h1>"+header,1)


def update(feed,baseline,store,destination):
    # Recheck all source receipts and document identities before updating history.
    inventory=collect(store,baseline,max(baseline["start"],feed["start"]))
    result=merge(feed,inventory,store)
    html=page(result)
    destination.mkdir(parents=True,exist_ok=False)
    atomic(destination/"inventory.json",encode(inventory))
    atomic(destination/"Radar-Update.html",html.encode())
    atomic(destination/"feed.json",encode(result))
    return result


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    for name in ("feed","baseline","capture","destination"):
        parser.add_argument(name,type=Path)
    args=parser.parse_args()
    out=update(json.loads(args.feed.read_bytes()),json.loads(args.baseline.read_bytes()),
               Store(args.capture),args.destination)
    print(out["queued"],"reports,",len(out["added"]),"added,",len(out["new_candidates"]),"priority additions")
