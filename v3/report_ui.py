"""Render the reviewed D10 replay as portable HTML. No external scripts."""
import json
import sys
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from html import escape as esc
from pathlib import Path

HERE=Path(__file__).parent
PIN="7756b4b5483cbc50f0bc0494f35409f9ebdf9f02661f40ee31e1c2bd47092db4"
FORMS=dict(zip("007757 013836 013841 046738 052414 052887 054282 055646 106624 113069 121855 123752 123926 128917 393084 483931".split(),
               "424B4 424B5 8-K 8-K 8-K 6-K 8-K 8-K 6-K 6-K 8-K 8-K 6-K 8-K 8-K 8-K".split()))
LABELS=dict(weekly_usd="매주 상환액",face_usd="채권 액면",shares="워런트 대상",strike_usd="행사가",
            effective="공시상 병합일",ratio="병합 비율",limit="승인 범위·한도",aggregate="누적 한도",
            due="기한",approval_effective="승인 효력 예정일")
EXTRAS={"013841":[("최초 매입가","$10,000,000")],"013836":[("기본 만기","2027-02-05"),("조건부 만기","2027-05-05")],
        "123752":[("9월 말 주주자본","$4,068,439")],"052887":[("잔여 원금","약 $1,680,000"),("연이율","12%")],
        "046738":[("첫 집행 순유입","$2,869,850")],"055646":[("추가 집행","$1,200,000")],
        "128917":[("상장증권 시총 기준","$50,000,000"),("공개 보유분 기준","$15,000,000")]}
KST=timezone(timedelta(hours=9))
def stamp(r):
    return datetime.fromisoformat(r["known"]).astimezone(KST).strftime("%Y.%m.%d %H:%M")

def metrics(r):
    result=[]
    for k,v in r["values"].items():
        if v is None:
            continue
        def fmt(n):
            if k.endswith("usd"):
                return "$"+n
            if k=="shares":
                return n+"주"
            if k in ("ratio","limit","aggregate"):
                return str(n)+"주 → 1주"
            return str(n)
        old=(r.get("before") or {}).get(k)
        result.append((LABELS[k],(fmt(old)+" → " if old and old!=v else "")+fmt(v)))
    return result

def key(r):
    k=r["source"][-6:]
    suffix="warrant" if k=="046738" and "/warrant/" in r["topic"] else r["state"]
    return k+"."+suffix

def report(i,r,copy,rows):
    symbol=r["symbol"]
    k=r["source"][-6:]
    intro,facts,up,risk,view=map(esc,copy)
    vals=metrics(r)
    brief=" · ".join(a+" "+b for a,b in vals)
    if not brief:
        brief=intro
    tabs="".join(f'<input type="radio" class="t{j}" name="tab{i}" id="t{i}-{j}" {"checked" if j==0 else ""}><label for="t{i}-{j}">{name}</label>' for j,name in enumerate(["핵심요약","재무현황","관련 자료"]))
    sections=""
    for j,(title,tag,content) in enumerate([("핵심 포인트","공시 사실",facts),("상승 트리거","조건부",up),("구조적 리스크","위험 요인",risk),("투자 시사점","해석",view)]):
        parts=content.split("|")
        body="<ul>"+"".join(f"<li>{s}</li>" for s in parts)+"</ul>" if len(parts)>1 else "<p>"+content+"</p>"
        sections+=f'<section class="s{j}"><h3>{title}<small>{tag}</small></h3>{body}</section>'
    data=vals+EXTRAS.get(k,[])
    financial="".join(f'<div><dt>{a}</dt><dd>{b}</dd></div>' for a,b in data)
    absent="".join(f'<div><dt>{a}</dt><dd>미확인</dd></div>' for a in ("실제 유통 주식 수","가용 현금","월평균 현금 소진액","현금 런웨이"))
    related={}
    for y in rows:
        if y["cik"]==r["cik"] and y["known"]<=r["known"]:
            related.setdefault(y["source"],[]).append(y)
    refs=""
    for acc,group in related.items():
        y=group[0]
        titles=" · ".join(a["title"] for a in group)
        refs+=f'<a class="ref" href="{esc(y["url"])}" target="_blank" rel="noopener noreferrer"><small>{stamp(y)} KST　{FORMS[acc[-6:]]} ↗</small><strong>{titles}</strong><small>{acc}</small></a>'
    return f'''<article class="{r['level']} {'rs' if r['topic'].startswith('split/') else ''}">
<details><summary><span class="card"><span class="line"><b>{symbol}</b><em>{r['level']}</em><time>{stamp(r)[5:]}</time></span>
<strong>{r['title']}</strong><span class="desc">{brief}</span><span class="arrow">›</span></span>
<span class="close" aria-label="상세 닫기">×</span></summary>
<div class="sheet"><div class="window"><header><span class="brand">RADAR　/　공시 리포트</span>
<div class="line"><b>{symbol}</b><em>{FORMS[k]}</em><time>{stamp(r)} KST</time></div></header>
<div class="tabs">{tabs}
<div class="pane core"><small>공시 요약　·　{r['level']}</small><h2>{intro}</h2>{sections}
<p class="note">접수 당시 자료로 작성한 과거 사례입니다. 상승 조건은 가설이며 가격 전망이 아닙니다.</p></div>
<div class="pane money"><h2>공시 수치와 일정</h2><dl>{financial}</dl><h3>재무현황</h3><dl>{absent}</dl>
<p class="note">이 분석에 연결된 자료에서 검증한 값만 표시합니다. 조달액이나 주주자본을 현금 잔액으로 계산하지 않습니다.</p></div>
<div class="pane sources"><h2>관련 자료</h2><p>선정한 공시 중 이 시점까지 접수된 자료입니다. 시간은 한국 기준입니다.</p>{refs}</div></div>
<footer><a href="{esc(r['url'])}" target="_blank" rel="noopener noreferrer">SEC 원문 보기　↗</a></footer></div></div>
</details></article>'''

def render(raw):
    if sha256(raw).hexdigest()!=PIN:
        raise ValueError("Unreviewed snapshot")
    r=json.loads(raw)
    rows=sorted(r["alerts"]+r["held"],key=lambda x:x["known"],reverse=True)
    notes={}
    for line in (HERE/"report_notes.tsv").read_text(encoding="utf-8").splitlines():
        k,*parts=line.split("\t")
        if k in notes or len(parts)!=5 or not all(parts):
            raise ValueError(k)
        notes[k]=parts
    if set(notes)!={key(x) for x in rows} or len(notes)!=len(rows):
        raise ValueError("coverage")
    cards="".join(report(i,x,notes[key(x)],rows) for i,x in enumerate(rows))
    filters="".join(f'<input type="radio" name="filter" id="{k}" {"checked" if k=="all" else ""}><label for="{k}">{label}</label>' for k,label in [("all","전체 22"),("prio","우선 10"),("rs","병합 5"),("hold","보류 5")])
    return f'''<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover"><title>Microcap Radar · 공시 리포트</title><style>{(HERE/"report_ui.css").read_text(encoding="utf-8")}</style></head>
<body><div class="feed"><div class="brand">MICROCAP RADAR　/　V3</div><h1>공시 알림</h1>
<p>2026.12.14 UTC 기준 과거 공시 · 한국 시간 표시<br>카드를 누르면 상세 리포트가 열립니다.</p>{filters}<main>{cards}</main></div>
<script>document.addEventListener('keydown',function(e){{if(e.key==='Escape'){{let d=document.querySelector('details[open]');if(d){{d.open=false;d.querySelector('summary').focus({{preventScroll:true}})}}}}}})</script></body></html>'''

if __name__=="__main__":
    print(render(Path(sys.argv[1]).read_bytes()))
