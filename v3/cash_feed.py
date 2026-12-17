"""Rebuild the D17 feed with reconciled SEC cash observations. No delivery."""
import argparse
from contextlib import closing
from datetime import date,timedelta
from decimal import Decimal
from html import escape as h
import json
from pathlib import Path
import re
import sqlite3
from urllib.parse import quote

from contracts import timestamp
from filing_text import split_submission
from filing_queue import batch
from float_snapshot import output as previous
from forensics import facts as parse
from liquidity import runway
from liquidity_scan import balances
from reconcile import select,validate,run
from sources import document,facts,seeds
from transport import Store,atomic,check,sha,encode

PERIODIC={"10-Q","10-K","20-F","10-Q/A","10-K/A","20-F/A"}
NUM=r"([0-9][0-9,]*)"


def amount(text, pattern):
    values={int(x.replace(",","")) for x in re.findall(pattern,text,re.I)}
    check(len(values)==1,"표 금액이 누락되거나 서로 다름")
    return values.pop()


def verify_table(t,cash,flow):
    scale=1000 if re.search(r"dollars in thousands.{0,145}Current assets:? Cash and cash equivalents",t,re.I) else 1
    actual=amount(t,r"Current assets:? Cash and cash equivalents \$ "+NUM)*scale
    used=amount(t,r"Net cash used in operating activities \("+NUM+r" *\)")*scale
    check(actual==cash and -used==flow,"원문과 XBRL 금액 불일치")
    capex=amount(t,r"Purchase of property and equipment \("+NUM+r" *\)")*scale
    software=0
    if "Capitalization of internally developed software (" in t:
        software=amount(t,r"Capitalization of internally developed software \("+NUM+r" *\)")*scale
    return dict(scale=scale,equipment=capex,software=software,
                doubt=bool(re.search(r"(?:conditions(?: and events)? raise|there is a) substantial doubt (?:about|regarding) the Company’s ability to continue as a going concern",t,re.I)))


def estimate(cash,flow,start,end,cut,investment=0):
    days=(date.fromisoformat(end)-date.fromisoformat(start)).days+1
    check(type(investment) is int and investment>=0,"investment")
    base=runway(cash,flow,days,end,cut)
    check(not base["over_120d"],"재무 기준일 120일 초과")
    gap=max(Decimal(0),6*Decimal(base["monthly_burn"] or "0")-Decimal(cash))
    return dict(six_month_operating_gap=str(gap),base=base,stress=runway(cash,flow-investment,days,end,cut),
                past=bool(base["zero_cash_day"] and base["zero_cash_day"]<=cut),
                current_cash=None,booked_funding=0)


def read(store,entry):
    c,a,form,day,at,name=entry[:6]
    key,url=document(c,a)
    raw=store.request(key,url)
    info=validate(raw,entry,store)
    check(timestamp(store.used[key]["received"])>=timestamp(at),"capture order")
    [text]=[t for p,_,t in split_submission(raw,c,a,form,name) if p["main"]]
    return text,dict(source=a,known=at,filed=day,form=form,digest=sha(raw),
                     url=url.rsplit("/",1)[0]+"/"+quote(info["primary"],safe=""))


# Narrow evidence rules. Gross amounts, loans, contracts and shelf capacity are
# separate from verified post-fee cash. Never feed these entries to cash totals.
RULES=[
 ("secured","the Lender funded an initial tranche in the principal amount of $650,000",
  "11월 9일 담보대출 첫 집행 원금 65만 달러. 약정 한도와 구분했습니다."),
 ("equity","Committed Equity Facility of up to $50 million",
  "주식 매각 계약 한도 5,000만 달러. 실제 인출액은 미확인입니다."),
 ("atm","suspended the at-the-market offering of its Class A common stock under the 2026 ATM Agreement",
  "A주 ATM은 10월 22일 중단 공시가 있습니다. 이후 재개 여부는 미확인입니다."),
 ("preferred","we may sell shares of our Series D Preferred Stock for aggregate gross proceeds of $33,765,033.95",
  "12월 초 공시상 D종 우선주 ATM 잔여 한도 약 3,377만 달러입니다."),
 ("convertible","received aggregate gross proceeds of $15.0 million from the initial and second closings",
  "전환사채 1·2차 총수입 1,500만 달러. 수수료와 사용액을 제외한 잔액은 미확인입니다."),
 ("preferred_sale","for aggregate gross proceeds of $400,000. In connection with the Offering",
  "우선주 사모 계약 총액 40만 달러. 재판매 등록 물량은 현금에 더하지 않았습니다."),
 ("resale","We will not receive any proceeds from the sale of the Shares by the Selling Stockholders",
  "기존 주주의 재판매 대금은 회사에 들어오지 않습니다.")]


def evidence(documents):
    out={}
    for t,meta in documents:
        for key,phrase,message in RULES:
            if phrase in t:
                out[key]=dict(meta,key=key,message=message,offset=t.index(phrase))
    return list(out.values())


def review(store,issuer,end):
    start=(date.fromisoformat(end)-timedelta(days=360)).isoformat()
    _,entries=select(store,issuer,start,end)
    periodic=[e for e in entries if e[2] in PERIODIC]
    check(periodic,"최근 정기보고서 없음")
    e=max(periodic,key=lambda x:(timestamp(x[4]),x[1]))
    check(e[2] in ("10-Q","10-K"),"해외 보고서 또는 수정본 별도 검토")
    k,url=facts(issuer)
    data=json.loads(store.request(k,url))
    check(int(data["cik"])==int(issuer["cik"]) and
          timestamp(store.used[k]["received"])>=timestamp(e[4]),"재무 데이터 식별 오류")
    tags=data["facts"]
    parsed=parse(tags,{e[1]:dict(filed=e[3])},end)
    cash,cf=parsed["cash"],parsed["operating"]
    check(cash and cf and cash["unit"]=="USD" and cash["pointer"][0]=="us-gaap",
          "동일 보고서의 달러 재무 수치 미확인")
    check(cash["value"]>=0 and cf["value"]<0,"음의 영업현금흐름 미확인")
    fields,status=balances(tags,cash)
    check(status!="conflict","제한 현금 합계 충돌")
    text,meta=read(store,e)
    v=verify_table(text,cash["value"],cf["value"])
    result=estimate(cash["value"],cf["value"],cf["start"],cf["end"],end,v["equipment"]+v["software"])
    docs=[(text,meta)]
    missing=[]
    for event in sorted(entries,key=lambda x:x[4]):
        if event[2] in ("8-K","424B5","S-1") and timestamp(event[4])>timestamp(e[4]):
            try:
                docs.append(read(store,event))
            except (ValueError,OSError,KeyError):
                missing.append(event[1])
    return dict(symbol=issuer["symbol"],cik=e[0],report=meta,cash=cash,flow=cf,
                facts_hash=store.used[k]["sha256"],balance_check=status,
                restricted=fields.get("RestrictedCash",fields.get("RestrictedCashAndCashEquivalents",{})).get("value"),events=evidence(docs),
                checked=[m["source"] for _,m in docs],missing=missing,**result,**v)


def collect(feed,store):
    index={s["cik"]:s for s in seeds()}
    checked={}
    for row in feed["reports"]:
        c=row["cik"]
        check(index[c]["symbol"]==row["symbol"],"issuer mismatch")
        checked[c]=index[c]
    accepted,held=[],{}
    for issuer in checked.values():
        try:
            accepted.append(review(store,issuer,feed["end"]))
        except (ValueError,OSError,KeyError,TypeError,IndexError) as error:
            held[issuer["symbol"]]=str(error)
    return dict(end=feed["end"],scope=len(checked),reports=sorted(accepted,key=lambda r:r["symbol"]),held=held)


def months(v):
    return f'{Decimal(v["months"]):.2f}개월' if v["months"] is not None else "미산정"


def panel(book):
    cards=[]
    for i,r in enumerate(book["reports"]):
        b=r["base"]
        links="".join(f'<p>{h(x["message"])} <a href="{h(x["url"])}">{h(x["form"])}</a></p>' for x in r["events"])
        danger="계속기업 불확실성 명시" if r["doubt"] else "계속기업 문구 검토 필요"
        restricted=(f'제한 현금 ${r["restricted"]:,} 별도' if r["restricted"] is not None
                    else "제한 현금 별도 대조 미완료")
        passed=" · 이미 지난 가정일" if r["past"] else ""
        missing=f'후속 자료 {len(r["missing"])}건 미확인' if r["missing"] else '선정 양식 본문 대조'
        cards.append(f'''<div class="floatrow cashrow"><b>{h(r["symbol"])}</b><span>{danger}</span>
<strong>영업 기준 {months(b)} · 일부 투자 포함 {months(r["stress"])}</strong>
<small>{r["cash"]["end"]} 현금 ${r["cash"]["value"]:,} · 월평균 영업 순유출 ${Decimal(b["monthly_burn"]):,.0f}</small><br>
<input id="cash{i}" type="checkbox"><label for="cash{i}">소진 가정과 자금조달 내역</label>
<div><p>{r["flow"]["start"]} ~ {r["flow"]["end"]} 영업 순유출 ${-r["flow"]["value"]:,} · {restricted}</p>
<p>영업 기준 소진 가정일 {b["zero_cash_day"] or "미산정"}{passed}. 실제 잔액은 미확인입니다.</p>
<p>결산일 기준 6개월 영업자금 부족분 가정 ${Decimal(r["six_month_operating_gap"]):,.0f}. 투자비와 부채 상환은 별도입니다.</p>
<p>유형자산 취득 ${r["equipment"]:,}와 확인된 소프트웨어 자본화 ${r["software"]:,}를 같은 기간의 지출로 계산했습니다.</p>
<a href="{h(r["report"]["url"])}">{r["report"]["filed"]} · {r["report"]["form"]}</a>
<p>{missing} · 순유입 미확인 금액은 제외</p>{links}</div></div>''')
    return (f'<div class="floatbox"><h2>현금과 런웨이</h2><p>미국 제출일 {h(book["end"])}까지 · 공시 기업 {book["scope"]}개 중 {len(cards)}개 대조</p>'
            '<p>결산일부터 같은 지출 속도가 이어졌을 때의 기간입니다. 오늘부터 남은 기간은 알 수 없습니다. '
            '후속 조달과 부채 상환은 계산에서 제외했습니다.</p>'+"".join(cards)+
            '<p>계산 보류 · '+h(", ".join(sorted(book["held"])) or "없음")+'<br>해외 보고서·수정본 또는 대조가 필요한 자료</p></div>')


def output(feed,store):
    feed=json.loads(encode(feed))
    _,page=previous(feed,store)
    book=collect(feed,store)
    marker='<div class="floatbox">'
    check(marker in page,"D17 template")
    return book,page.replace(marker,panel(book)+marker,1)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("cache",type=Path)
    p.add_argument("destination",type=Path)
    source=p.add_mutually_exclusive_group(required=True)
    source.add_argument("--feed",type=Path)
    source.add_argument("--rebuild",nargs=3,metavar=("DB","START","END"))
    p.add_argument("--fetch-missing",action="store_true")
    args=p.parse_args()
    store=Store(args.cache,live=args.fetch_missing)
    if args.rebuild:
        db,start,end=args.rebuild
        check(run(Path(db),store,start,end)["complete"]==len(seeds()),"incomplete collection")
        with closing(sqlite3.connect(db)) as con:
            feed=batch(con,start,end)
    else:
        feed=json.loads(args.feed.read_bytes())
    book,page=output(feed,store)
    atomic(args.destination,page.encode())
    print(json.dumps(book,ensure_ascii=False,indent=2))
