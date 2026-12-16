"""Reviewed D11 corrections supplement the historical D10 feed."""
import json
from pathlib import Path
from unittest.mock import patch
import report_ui as ui
from transport import check, sha

COPY={
    "049880":(
        "공모 순유입액을 459만 달러에서 약 558만 달러로 바로잡았습니다.",
        "10월 9일 원공시의 수수료·비용 차감 후 순유입액이 약 99만 달러 상향 정정됐습니다.|회사는 다른 공시 내용에 변경이 없다고 밝혔습니다.",
        "기존 추정치보다 가용 자금이 많고 현금 소진 속도가 유지된다면 다음 조달까지의 시간이 길어질 수 있습니다.",
        "정정일에 99만 달러가 새로 들어온 것은 아닙니다. 원래 공모의 사전납입 워런트와 일반 워런트 조건은 그대로입니다.",
        "기존 순유입액을 새 값으로 교체하세요. 현금 잔액에 558만 달러를 또 더하면 같은 거래를 중복 계산하게 됩니다."),
    "054135":(
        "모바일 게임 매입 대금이 3천만 달러에서 300만 달러로 정정됐습니다.",
        "11월 24일 원공시의 총대가를 10분의 1로 수정했습니다.|원계약의 A종 보통주 250만 주와 워런트 250만 개 지급 조건은 바뀌지 않았습니다.",
        "인수한 게임에서 매출과 현금 유입이 확인되고 신규 주식 공급을 흡수할 수 있다면 거래의 경제성이 개선될 수 있습니다.",
        "표기 금액은 줄었지만 계약상 지급할 주식과 워런트 수량은 줄지 않았습니다. 워런트 최초 행사가는 0.40달러입니다.",
        "2,700만 달러를 현금 절감액으로 계산하지 마세요. 실제 주식 발행과 워런트 행사, 재판매 가능 여부는 따로 확인해야 합니다.")
}


def usd(v):
    return ("약 " if v["approximate"] else "")+f"${v['usd']:,}"


def render(raw, state):
    check(state["status"]=="ready" and state["cutoff"]=="2026-12-14T23:59:59Z","complete sample only")
    page=ui.render(raw)
    a,rest=page.split("<main>")
    old,b=rest.split("</main>")
    base=json.loads(raw)
    rows=sorted(base["alerts"]+base["held"],key=lambda x:x["known"],reverse=True)
    cards=[(r["known"],"<article "+s) for r,s in zip(rows,old.split("<article ")[1:],strict=True)]
    docs=json.loads(Path("inputD11.json").read_bytes())["docs"]
    changes=[x for x in state["current"] if x["cik"]=="0002058584"]
    check(len(changes)==2 and {x["source"][-6:] for x in changes}==set(COPY),"correction set")
    refs=[]
    for x in changes:
        d=docs[x["prior"][-6:]]
        refs.extend([x,dict(x,known=d["accepted"],source=d["acc"],title=x["title"].replace("정정","최초 보고"),
                            url=d["meta"]["url"].rsplit("/",1)[0]+"/"+d["part"])])
    refs.sort(key=lambda x:x["known"],reverse=True)
    with patch.dict(ui.FORMS,{k:d["form"] for k,d in docs.items()}),patch.dict(ui.LABELS,{"revision":"정정 내역"}):
        for i,x in enumerate(changes,22):
            k=x["source"][-6:]
            check(x["state"]=="amend" and x["source"]==docs[k]["acc"],"identity")
            view=dict(x,values={"revision":usd(x["values"])},before={"revision":usd(x["before"])})
            markup=ui.report(i,view,COPY[k],refs).replace('<article class="','<article class="revision ',1)
            cards.append((x["known"],markup))
    a=a.replace("전체 22","전체 24").replace("우선 10","우선 12")
    a=a.replace("</style>","#fix:checked~main article:not(.revision){display:none}.feed>label{font-size:12px;padding:10px 8px;margin-right:3px}.revision .desc{color:#ffd799}</style>")
    a+='<input type="radio" name="filter" id="fix"><label for="fix">정정 2</label>'
    return a+"<main>"+"".join(c for _,c in sorted(cards,key=lambda z:z[0],reverse=True))+"</main>"+b


if __name__=="__main__":
    from journal import EXTRA, sync
    import sys
    check(sha(Path("inputD11.json").read_bytes())==EXTRA,"manifest")
    print(render(Path("alertsD10.json").read_bytes(),sync(sys.argv[1],"2026-12-14T23:59:59Z")))
