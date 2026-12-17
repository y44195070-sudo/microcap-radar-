"""Offline report for one completed D12 window."""
from html import escape as h
from pathlib import Path
from collections import Counter
import json
import sys
from report_ui import stamp
from filing_queue import version, timestamp
from transport import check

HERE=Path(__file__).parent
LABELS={"start_et":"정지 시작 ET","end_et":"정지 종료 ET","registered":"등록 대상 상한",
 "ratio":"전환 비율","withdrawn":"철회 안건","remaining_items":"유지 안건","days":"연속 영업일",
 "letter":"통지일","attachment":"추가 첨부","parent":"원접수번호","price":"인수가","issued":"발행 주식","shares":"대상 주식","file":"등록번호","strike":"최초 행사가",
 "cash":"하한 도달 후 현금 행사","maximum":"하한 도달 후 대체 무현금 행사","floor":"가격 하한","factor":"대체 무현금 행사 배수",
 "owner":"보고자","rsu":"RSU 수량","vote":"투표 변경 마감","meeting":"주총 재개","base":"기초 양식","day":"효력일","pct":"보고 지분율"}


def value(k,v):
    v=h(v)
    if k in {"floor","price","strike"}:
        return "$"+v
    return v+("주" if k in {"cash","maximum","issued","shares","registered"} else {"pct":"%","factor":"배"}.get(k,""))


def classes(r):
    kind=r["kind"]
    return [k for k,yes in [("delta",r.get("delta")),("prio",r["level"]=="우선"),("rs",kind in {"split","proposal"}),
            ("hold",r["level"]=="검토"),("supply",kind in {"note","closed","placement","ceiling","resale","repricing","withdraw","deregister","effect","trust","withdraw_vote","cancel_effect"}),
            ("edit",r["category"]=="amendment")] if yes]


def card(i,r,rows,copy):
    fields=[(LABELS[k],value(k,v)) for k,v in r["values"].items()]
    if r["kind"]=="split":
        fields=[("승인 비율","20주 → 1주"),("효력일","미확인")]
    if r["kind"]=="proposal":
        fields=[("안건 범위","2~10주 → 1주"),("최종 비율","미확인")]
    summary=fields[0] if fields else None
    brief=" · ".join(k+" "+v for k,v in fields[:2]) if summary else h(copy[0].split("|")[0])
    if r["kind"]=="ceiling":
        brief="하한·전량 무현금 행사 가정　"+value("maximum",r["values"]["maximum"])
    tabs="".join(f'<input type="radio" class="t{j}" name="n{i}" id="p{i}-{j}" {"checked" if not j else ""}><label for="p{i}-{j}">{label}</label>' for j,label in enumerate(("핵심요약","재무현황","관련 자료")))
    blocks=""
    for j,(label,tag,body) in enumerate(zip(("핵심 포인트","상승 트리거","구조적 리스크","투자 시사점"),("본문 기준","조건부","위험 요인","해석"),copy,strict=True)):
        content="".join(f"<p>{h(line)}</p>" for line in body.split("|"))
        blocks+=f'<section class="s{j}"><h3>{label}<small>{tag}</small></h3>{content}</section>'
    grid="".join(f"<div><dt>{k}</dt><dd>{v}</dd></div>" for k,v in fields)
    refs=""
    for y in rows:
        if y["cik"]==r["cik"] and timestamp(y["known"])<=timestamp(r["known"]):
            refs+=f'<a class="ref" href="{h(y["url"])}" target="_blank" rel="noopener noreferrer"><small>{stamp(y)} KST · {h(y["form"])} ↗</small><strong>{h(y["title"])}</strong><small>{y["source"]}</small></a>'
    if r.get("attachment_url"):
        refs+=f'<a class="ref" href="{h(r["attachment_url"])}">첨부 원문 ↗</a>'
    title=h(r["title"])
    if r.get("delta"):
        title="〔추가〕 "+title
    if r.get("provisional"):
        form_hint=" · 잠정"
    else:
        form_hint=""
    form=h(r["form"])+form_hint
    sym=h(r["symbol"])
    level=r["level"]
    url=h(r["url"])
    return f'''<article class="{level} {' '.join(classes(r))}"><details><summary>
<span class="card"><span class="line"><b>{sym}</b><em>{level}</em><small>{form}</small><time>{stamp(r)[5:]}</time></span>
<strong>{title}</strong><span class="desc">{brief}</span><span class="arrow">›</span></span><span class="close" aria-label="닫기">×</span></summary>
<div class="sheet"><div class="window"><header><span class="brand">RADAR　/　공시 리포트</span><div class="line"><b>{sym}</b><em>{form}</em><time>{stamp(r)} KST</time></div></header>
<div class="tabs">{tabs}<div class="pane core"><small>제출일 {r['filed']} · 미국 기준</small><h2>{title}</h2><dl>{grid}</dl>{blocks}
<p class="note">공시 본문을 규칙으로 분류한 과거 사례입니다. 조건부 해석은 가격 예측이 아닙니다.</p></div>
<div class="pane money"><h2>공시 수치와 일정</h2><dl>{grid or '<dt>이 문서에서 추출한 수치 없음</dt>'}</dl><h3>재무현황</h3><p>실제 유통량, 현금, 월 소진액과 런웨이는 이 분석에서 미확인입니다.</p></div>
<div class="pane sources"><h2>관련 자료</h2><p>조회 기간 중 이 공시까지 접수된 같은 회사 자료입니다.</p>{refs}</div></div>
<footer><a href="{url}" target="_blank" rel="noopener noreferrer">SEC 원문 보기　↗</a></footer></div></div></details></article>'''


def render(batch,extra=None):
    rows=sorted(batch["reports"],key=lambda r:(timestamp(r["known"]),r["source"]),reverse=True)
    check(batch["engine"]==version() and not batch["blocked"] and not batch["failed"] and
          batch["queued"]==len(rows),"incomplete or old batch")
    notes={}
    for line in (HERE/"briefs.tsv").read_text(encoding="utf8").splitlines():
        k,*copy=line.split("\t")
        check(len(copy)==4 and k not in notes and all(copy),"notes")
        notes[k]=copy
    if extra:
        notes.update(extra)
    counts=Counter(k for r in rows for k in classes(r))
    counts["all"]=len(rows)
    filters=""
    css=(HERE/"report_ui.css").read_text()
    for k,label in [("all","전체")]+([("delta","이번 추가")] if counts["delta"] else [])+[("prio","우선"),("supply","공급"),("rs","병합"),("edit","변경 양식"),("hold","검토")]:
        filters+=f'<input type="radio" name="filter" id="{k}" {"checked" if k=="all" else ""}><label for="{k}">{label} {counts[k]}</label>'
        if k!="all":
            css+=f"#{k}:checked~main article:not(.{k}){{display:none}}"
    cards="".join(card(i,r,rows,notes[r["kind"]]) for i,r in enumerate(rows))
    return f'''<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>Radar · SEC 공시 분석</title><style>{css}
.card small{{color:#aec4da}}.pane dl:empty{{display:none}}section p+p{{margin-top:9px}}.feed>label{{padding:9px 12px}}
</style></head><body><div class="feed"><div class="brand">MICROCAP RADAR　/　V3</div><h1>공시 분석</h1>
<p>미국 제출일 {batch['start']} ~ {batch['end']}<br>카드 시각은 한국 접수 시각 · 과거 자료 · 발송 꺼짐<br>우선은 검토 순서이며 필터 간 중복이 있습니다.</p>{filters}<main>{cards}</main></div>
<script>document.addEventListener("keydown",e=>{{if(e.key==="Escape") document.querySelector("details[open]")?.removeAttribute("open")}})</script></body></html>'''


if __name__=="__main__":
    print(render(json.loads(Path(sys.argv[1]).read_bytes())))
