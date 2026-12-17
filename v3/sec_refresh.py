"""Fresh SEC overlap capture with a provisional lane. No production writes."""
import argparse
from datetime import date,timedelta
from html import escape as h
import json
from pathlib import Path
from urllib.parse import quote
from zoneinfo import ZoneInfo

from contracts import timestamp
from ingest import filings
from reconcile import validate,ERRORS
from sources import SEC,document,prefetch,seeds
from transport import Store,atomic,check,encode,sha

ET=ZoneInfo("America/New_York")
KST=ZoneInfo("Asia/Seoul")


def query(cik):
    return "sub_"+cik, SEC+"/submissions/CIK"+cik+".json"


def scope(store,issuer,start):
    c=issuer["cik"]
    key,url=query(c)
    data=json.loads(store.request(key,url))
    receipt=store.used[key]
    observed=receipt["received"]
    local=timestamp(observed).astimezone(ET).date().isoformat()
    check(start<=local,"future scope")
    check(c==data["cik"] and (issuer["symbol"],issuer["venue"]) in
          zip(data["tickers"],data["exchanges"],strict=True),"issuer mismatch")
    part=data["filings"]
    check(isinstance(part["files"],list) and all(f["filingTo"]<start for f in part["files"]),
          "archive overlaps coverage")
    recent=filings(part["recent"],c,key,observed)
    check(recent,"empty SEC history")
    entries=[v for v in recent.values() if v[3]>=start]
    return dict(cik=c,symbol=issuer["symbol"],observed=observed,index_hash=receipt["sha256"],
                eastern_date=local,expected=len(entries),url=url),entries


def verify(store,e):
    c,acc=e[:2]
    key,url=document(c,acc)
    raw=store.request(key,url)
    meta=validate(raw,e,store)
    received=store.used[key]["received"]
    check(timestamp(received)>=timestamp(e[4]),"body before acceptance")
    return dict(meta,cik=c,source=acc,digest=sha(raw),received=received,
                url=url.rsplit("/",1)[0]+"/"+quote(meta["primary"],safe=""),raw_url=url)


def compare(rows,prior,start,cut):
    old={}
    for r in prior["reports"]:
        if r["filed"]>=start:
            k=r["cik"],r["source"]
            check(k not in old,"duplicate baseline")
            old[k]=r
    result=[]
    seen=set()
    for row in rows:
        k=row["cik"],row["source"]
        check(k not in seen,"duplicate capture")
        seen.add(k)
        p=old.get(k)
        if p:
            check(all(row[x]==p[x] for x in ("digest","form","filed","symbol")) and
                  timestamp(row["accepted"])==timestamp(p.get("known",p.get("accepted"))),
                  "changed prior accession "+row["source"])
        older = row["filed"] < prior["end"] or (
            row["filed"]==prior["end"] and prior.get("mode")!="collection_only")
        stage="unchanged" if p else "backfill" if older else "new"
        result.append(dict(row,stage=stage,provisional=row["filed"]>=cut))
    check(not old.keys()-seen,"previous filing disappeared")
    return sorted(result,key=lambda r:(timestamp(r["accepted"]),r["source"]),reverse=True)


def warm(store,requests):
    if store.live:
        try:
            prefetch(store,requests)
        except ValueError:
            # The serial, validated pass retries any uncached request.
            pass


def collect(store,prior,start,universe=None):
    check(date.fromisoformat(start).isoformat()==start and prior["start"]<=start<=prior["end"],
          "overlap required")
    check(not prior.get("blocked") and not prior.get("failed") and prior.get("complete",True)
          and len(prior["reports"])==prior.get("queued",len(prior["reports"])),"invalid baseline")
    issuers=seeds() if universe is None else universe
    previous={x["cik"]:x for x in prior.get("issuers",[])}
    check(not previous or set(previous)=={i["cik"] for i in issuers},"universe changed")
    warm(store,[query(i["cik"]) for i in issuers])
    indexes,entries,rows,errors=[],[],[],[]
    for i in issuers:
        try:
            meta,selected=scope(store,i,start)
            if i["cik"] in previous:
                check(timestamp(meta["observed"])>timestamp(previous[i["cik"]]["observed"]),"stale capture")
            indexes.append(meta)
            entries.extend((i["symbol"],e) for e in selected)
        except ERRORS as exc:
            errors.append([i["symbol"],"index",str(exc)])
    warm(store,[document(*e[:2]) for _,e in entries])
    for symbol,e in entries:
        try:
            rows.append(dict(verify(store,e),symbol=symbol))
        except ERRORS as exc:
            errors.append([symbol,e[1],str(exc)])
    check(not errors and len(indexes)==len(issuers) and len(entries)==len(rows),str(errors))
    # If collection crosses midnight, use the earliest Eastern day for all rows.
    cut=min(m["eastern_date"] for m in indexes)
    check(cut>=prior["end"],"older than baseline")
    reports=compare(rows,prior,start,cut)
    return dict(start=start,end=cut,complete=True,issuers=indexes,reports=reports,
                queued=len(reports),prior_hash=sha(encode(prior)),mode="collection_only",
                first_index=min((x["observed"] for x in indexes),key=timestamp),
                last_index=max((x["observed"] for x in indexes),key=timestamp))


def stamp(s):
    return timestamp(s).astimezone(KST).strftime("%m/%d %H:%M:%S")


def render(data):
    rows=data["reports"]
    new=[r for r in rows if r["stage"]!="unchanged"]
    cards=[]
    for r in new+[r for r in rows if r["stage"]=="unchanged"]:
        badge={"new":"신규","backfill":"이전 날짜 추가","unchanged":"재확인"}[r["stage"]]
        if r["provisional"]:
            badge+=" · 잠정"
        cards.append(f'''<article class="{r['stage']}"><b>{h(r["symbol"])}</b>　{h(r["form"])} <em>{badge}</em>
<p>미국 제출일 {r["filed"]} · 접수 {stamp(r["accepted"])} KST<br>{r["source"]} · 본문 외 문서 {r["parts"]-1}개</p>
<a href="{h(r["url"])}">공시 본문 ↗</a>　<a href="{h(r["raw_url"])}">전체 원문 ↗</a></article>''')
    roster="".join(f'<p>{h(i["symbol"])} · {i["expected"]}건 · {stamp(i["observed"])} KST</p>' for i in data["issuers"])
    return f'''<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Radar · SEC 수집 기록</title><style>
body{{background:#091521;color:#f1f8ff;max-width:680px;margin:24px auto;padding:0 15px;font:15px/1.6 system-ui;word-break:keep-all;overflow-wrap:anywhere}}
article,details{{border:1px solid #294155;border-radius:15px;margin:10px 0;padding:14px;background:#122638}}
h1{{margin:4px 0;font-size:26px}}b{{font-size:19px}}p{{color:#bdcede;font-size:13px}}a,small,strong{{color:#81e9d1}}a{{display:inline-block;padding:5px 0}}
em{{display:inline-block;font:600 12px system-ui;color:#ffd394;margin-left:6px}}.unchanged em{{color:#aac4df}}
#all:not(:checked)~article.unchanged{{display:none}}label,summary{{cursor:pointer;padding:8px 0}}label{{display:inline-block}}
</style><small>MICROCAP RADAR　/　V3</small><h1>SEC 공시 수집 기록</h1>
<strong>{len(data["issuers"])}개사 조회 · 원문 {len(rows)}건 확인 · 추가 {len(new)}건</strong>
<p>목록 조회 {stamp(data["first_index"])} ~ {stamp(data["last_index"])} KST<br>
미국 제출일 {data["start"]}부터 조회했습니다. {data["end"]} 이후 제출분은 잠정치입니다. 이전 날짜 추가는 직전 자료에 없던 과거 제출분입니다.</p>
<details><summary>종목별 조회 시각과 건수</summary>{roster}</details>
<input type="checkbox" id="all"><label for="all">기존 공시 {len(rows)-len(new)}건도 보기</label>
{"".join(cards)}</html>'''


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("prior",type=Path)
    p.add_argument("capture",type=Path)
    p.add_argument("destination",type=Path)
    p.add_argument("--start")
    p.add_argument("--live",action="store_true")
    args=p.parse_args()
    baseline=json.loads(args.prior.read_bytes())
    start=args.start or max(baseline["start"],(date.fromisoformat(baseline["end"])-timedelta(days=6)).isoformat())
    if args.live:
        args.capture.mkdir(parents=True,exist_ok=False)
    args.destination.mkdir(parents=True,exist_ok=False)
    result=collect(Store(args.capture,live=args.live),baseline,start)
    atomic(args.destination/"Radar-SEC.html",render(result).encode())
    atomic(args.destination/"inventory.json",encode(result))
