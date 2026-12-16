"""Historical class-specific float bounds for the verified D16 feed."""
import re
import json
import sys
from datetime import date
from html import escape as h
from pathlib import Path

import share_scenarios
from contracts import timestamp
from deal_links import DATE, NUMBER, inspect, one
from followup import iso
from ownership import bounds, day
from transport import Store, check

LIMIT = 10_000_000


def qty(x):
    return int(x.replace(",", ""))


def span(total, basis, asof, lots, *, model=False, complete=False):
    # Multiple reports of one issued block share the canonical lot identifier.
    result = bounds(total,lots,basis=basis,asof=asof,complete=complete)
    result["screen"] = ("conditional" if model else
                        "within" if result["upper"] <= LIMIT else
                        "above" if result["lower"] > LIMIT else "unknown")
    return result


def comparison(shares, envelope):
    check(type(shares) is int and shares >= 0, "share count")
    lo, hi = envelope["lower"], envelope["upper"]
    check(0 <= lo <= hi,"bounds")
    # Exact fractions. The minimum applies only for a positive denominator.
    return dict(over_upper=[shares,hi] if hi else None,
                over_lower=[shares,lo] if lo else None,
                exact=[shares,envelope["point"]] if envelope["point"] else None)


def snapshot(row, asof, kind, total, *, locked=None, model=False, **facts):
    check(date.fromisoformat(asof)<=date.fromisoformat(row["filed"]), "future basis")
    basis = row["cik"]+"/"+kind
    lots = []
    if locked is not None:
        lots.append(dict(lot=row["source"]+"/additional",shares=locked,source=row["source"],
                         basis=basis,asof=asof,state="restricted",disjoint=True))
    return dict(symbol=row["symbol"],basis=basis,share_class=kind,asof=asof,
                known=row["known"],sources=[row["source"]],urls=[row["url"]],
                outstanding=total,model=model,locked=locked,
                envelope=span(total,basis,asof,lots,model=model),**facts)


def group(row,text):
    total, prior, extra = map(qty,one("Based on "+NUMBER+" WISeSat Ordinary Shares outstanding "
        r"\(consisting of "+NUMBER+" WISeSat Ordinary Shares outstanding as of the Closing plus the "
        +NUMBER+" Additional Shares",text))
    when, amount = one("On "+DATE+", the Issuer issued "+NUMBER+" Additional Shares to SEALSQ",text)
    check(total==prior+extra and extra==qty(amount)>0 and
          "The Additional Shares are subject to the lock-up described under" in text
          and day(one(r"<dateOfEvent>([0-9/]+)</dateOfEvent>",text))==iso(when)
          and one(r"<issuerCIK>(\d+)</issuerCIK>",text).zfill(10)==row["cik"],
          "additional share identity")
    return snapshot(row,iso(when),"Ordinary",total,locked=extra,rule="additional")


def resale(row,text):
    [(count, when)] = set(re.findall("based on "+NUMBER+" shares of common stock outstanding as of "+DATE,text,re.I))
    post = qty(one("Shares of Common Stock outstanding after completion of this offering "+NUMBER+
                   " Shares, assuming the conversion of all Series D Preferred Stock at the Floor Price",text))
    offered = qty(one("Common Stock Offered by Selling Stockholders "+NUMBER+" Shares",text))
    check(offered==qty(row["values"]["shares"]) and qty(count)+offered==post,"resale reconciliation")
    result = snapshot(row,iso(when),"Common",qty(count),rule="resale",conditional=offered,post=post)
    result["comparison"] = comparison(offered,result["envelope"])
    return result


def proxy(row,text):
    total, when = one("beneficial ownership of the shares of common stock is calculated based on "+
                      NUMBER+" shares of our common stock outstanding as of "+DATE,text)
    owners = qty(one(r"All Directors and Executive Officers of the Company as a Group \(Eleven Individuals\) "+NUMBER,text))
    reported = qty(one(r"Alpha Capital Anstalt\(13\) "+NUMBER,text))
    shares,rights = map(qty,one(r"Includes: \(i\) "+NUMBER+r" shares of Common Stock; and \(ii\) "+NUMBER+
        " shares of Common Stock issuable upon the exercise of Pre-Funded Warrants",text))
    check(reported==shares+rights and "issuable upon the exercise of options" in text
          and "RSUs held directly" in text,"beneficial components")
    return snapshot(row,iso(when),"Common",qty(total),rule="ownership",insider_reported=owners,
                    holder_reported=reported,holder_issued=shares,holder_rights=rights)


def record(row,text):
    when,a,b = one("As of the record date of "+DATE+r" \(the “Record Date”\), there were \(i\) "+
                   NUMBER+r" shares of Class A Common Stock issued and outstanding, \(ii\) "+
                   NUMBER+" shares of the Company’s Class B Common Stock",text)
    return snapshot(row,iso(when),"Class A",qty(a),rule="record",other_class=qty(b))


def closing(prior,row,tx,cache):
    check(prior["cik"]==row["cik"] and tx["sources"]==[prior["source"],row["source"]]
          and timestamp(prior["known"])<=timestamp(row["known"]), "pair")
    t,_ = inspect(prior,cache)
    c,get = inspect(row,cache)
    lock,lock_meta = get("EX-10.3")
    release,release_meta = get("EX-99.2")
    a,b,when = one("Class A Ordinary Shares and Class B Ordinary Shares currently issued and outstanding is "+
                   NUMBER+" and "+NUMBER+" as of "+DATE,t)
    post,post_b = one("issued and outstanding shares will consist of "+NUMBER+" Class A Ordinary Shares and "+
                      NUMBER+" Class B Ordinary Shares, assuming the exercise in full of the Pre-Funded Warrants",t)
    closing_day, issued = one(r"On "+DATE+r", the Company closed the Offering and issued \(i\) "+
                              NUMBER+" Class A Ordinary Shares",c)
    check(iso(when)<=iso(closing_day) and qty(issued)==tx["issued"] and qty(b)==qty(post_b)
          and qty(a)+qty(issued)+tx["remaining_pre"]==qty(post)
          and qty(one("the Company would have "+NUMBER+" Class A Ordinary Shares issued and outstanding",release))==qty(post),
          "closing reconciliation")
    check("through thirty (30) days after the closing of the Offering" in c and
          "ending thirty (30) days after the Closing" in lock and
          "shareholders holding at least ten percent (10%)" in c, "lock terms")
    base = snapshot(prior,iso(when),"Class A",qty(a),rule="prior",other_class=qty(b))
    estimate = snapshot(row,iso(closing_day),"Class A",qty(a)+qty(issued),rule="closing",model=True,
                        lock_days=30,post_pre=qty(post),issued=qty(issued),remaining_pre=tx["remaining_pre"])
    estimate["sources"]=tx["sources"]
    estimate["urls"]=[prior["url"],row["url"],lock_meta["url"],release_meta["url"]]
    estimate["cases"]=[dict(reset=r["reset"],alternative=r["alternative"],
        with_pre=comparison(r["additional_with_pre"],estimate["envelope"]),
        without_pre=comparison(r["additional_without_pre"],estimate["envelope"])) for r in tx["cases"]]
    return [base,estimate]


RULES={"group":group,"resale":resale,"repricing":proxy,"proposal":record}


def collect(batch,supply,cache):
    rows = {r["source"]:r for r in batch["reports"]}
    covered, pending, values = set(), {}, []
    for acc,row in rows.items():
        kind = row["kind"]
        if kind not in RULES:
            if kind in ("ceiling","closed"):
                pending[acc]="missing verified pair"
            continue
        try:
            t,_ = inspect(row,cache)
            if kind=="group":
                raw=(cache/row["digest"]).read_bytes()
                from filing_text import split_submission
                [body]=[b for p,b,_ in split_submission(raw,row["cik"],acc,row["form"],"") if p["main"]]
                t=" ".join(body.decode("utf8").split())
            values.append(RULES[kind](row,t))
            covered.add(acc)
        except ValueError as error:
            pending[acc]=str(error)
    for tx in supply["transactions"]:
        if tx["kind"]!="offering":
            continue
        a,b=tx["sources"]
        check(a in pending and b in pending and a!=b,"duplicate pair")
        try:
            values.extend(closing(rows[a],rows[b],tx,cache))
            covered.update((a,b))
            del pending[a],pending[b]
        except ValueError as error:
            pending[a]=pending[b]=str(error)
    return dict(mode="retrospective",limit=LIMIT,snapshots=sorted(values,key=lambda v:timestamp(v["known"]),reverse=True),
                covered=len(covered),pending=pending,outside_scope=sorted(rows.keys()-covered-pending.keys()))


def percent(pair):
    if not pair:
        return "미산정"
    n,d=pair
    # Truncate a lower bound instead of rounding it up.
    tenths=n*1000//d
    return f"{tenths//10:,}.{tenths%10}%"


def explanation(r):
    k=r["rule"]
    if k=="closing":
        return (f'공모 전 A주에 종결 발행 {r["issued"]:,}주만 더했습니다. 그 사이 다른 변동이 없다는 가정입니다. '
                f'선납형 잔여분 {r["remaining_pre"]:,}주까지 행사하면 {r["post_pre"]:,}주입니다. '
                '임원·이사와 10% 이상 주주의 30일 락업은 예외와 수량이 불확실해 차감하지 않았습니다.')
    if k=="prior":
        return f'공모 전 A주 기준입니다. 별도 B주 {r["other_class"]:,}주와 공모 예정 물량은 제외했습니다.'
    if k=="record":
        return f'의결권 기준일의 A주입니다. B주 {r["other_class"]:,}주와 병합 제안 수치는 제외했습니다.'
    if k=="ownership":
        return (f'임원·이사 신고분 {r["insider_reported"]:,}주에는 옵션 등 권리가 섞여 있습니다. '
                f'Alpha 신고분 {r["holder_reported"]:,}주는 보통주 {r["holder_issued"]:,}주와 '
                f'선납형 권리 {r["holder_rights"]:,}주로 나뉩니다. 보유 신고만으로 차감하지 않았습니다.')
    if k=="additional":
        return (f'추가 발행분 {r["locked"]:,}주에 공시된 락업을 적용했습니다. 복수 보고자의 중복 지분이나 '
                '전환 가정 수량은 차감하지 않았습니다. 이후 해제 여부는 미확인입니다.')
    return (f'시리즈 D 전환 가정 {r["conditional"]:,}주는 기준일 주식 수에 포함하지 않았습니다. '
            f'전량 하한 전환 가정 물량은 당시 유통 상한의 {percent(r["comparison"]["over_upper"])}입니다. '
            '등록 수량은 실제 매도량과 다를 수 있습니다.')


STYLE="""
.floatbox{padding:16px;border-radius:17px;background:#102439;margin:16px 0 24px}
.floatbox h2{font-size:20px;color:#f2f8ff}.floatbox p{font-size:13px;color:#bed0e1;margin:6px 0 10px}
.floatrow{padding:13px 0;border-top:1px solid #2c445b;font-size:14px}
.floatrow b{font-size:17px}.floatrow small{color:#bed0e1}
.floatrow span{display:inline-block;color:#ffd393;background:#362f2a;border-radius:8px;padding:3px 7px;font-size:12px;margin-left:6px}
.floatrow .within{color:#92eedb;background:#153e40}
.floatrow strong{display:block;font-size:18px;color:#fff;font-variant-numeric:tabular-nums}
.floatrow a{color:#94d9ff;display:inline-block;margin-right:12px;padding:6px 0;font-size:13px}
.floatrow label{color:#9beed9;display:inline-block;padding:9px 0}
.floatrow input:not(:checked)~div{display:none}.floatrow input:checked+label:after{content:"  −"}
.floatrow input:not(:checked)+label:after{content:"  ＋"}.estimate .ratio{display:block;color:#ffdcac;margin-top:7px}
"""


def panel(book):
    tags={"within":"당시 1,000만 이하","unknown":"판정 보류","conditional":"조건부 추정","above":"당시 1,000만 초과"}
    blocks=[]
    for i,r in enumerate(book["snapshots"]):
        env=r["envelope"]
        tag=env["screen"]
        links="".join(f'<a href="{h(url)}">SEC 원문 {j}</a>' for j,url in enumerate(r["urls"],1))
        blocks.append(f'''<div class="floatrow"><b>{h(r["symbol"])}</b><span class="{tag}">{tags[tag]}</span>
<br><small>{r["asof"]} · {h(r["share_class"])} · {"추정 " if r["model"] else ""}발행잔액 {r["outstanding"]:,}주</small>
<strong>{"조건부 " if r["model"] else ""}유통 상한 {env["upper"]:,}주</strong>
<input id="basis{i}" type="checkbox"><label for="basis{i}">계산 근거</label>
<div><p>{h(explanation(r))}</p>{links}</div></div>''')
    return (f'<div class="floatbox"><h2>유통주식 수 · 기준일별 상한</h2>'
            f'<p>공시 {book["covered"]}건 반영 · 보류 {len(book["pending"])}건 · 대상 외 {len(book["outside_scope"])}건</p>'
            '<p>해당 종류의 발행잔액에서 확인된 처분 제한분만 뺐습니다. 실제 유통량은 더 적을 수 있습니다. '
            '기준일 이후 변동은 반영하지 않았습니다.</p>'+"".join(blocks)+'</div>')


def ratios(page,book,supply):
    for r in book["snapshots"]:
        if r["rule"]!="closing":
            continue
        [i]=[idx for idx,tx in enumerate(supply["transactions"]) if tx["sources"]==r["sources"]]
        for case in r["cases"]:
            for skip,key in enumerate(("with_pre","without_pre")):
                code=f'{int(case["reset"])}{int(case["alternative"])}{skip}'
                target=f'<div class="estimate v{code}">'
                start=page.index(target,page.index(f'id="case{i}p0"'))
                end=page.index('</div>',start)
                label=percent(case[key]["over_upper"])
                page=page[:end]+f'<span class="ratio">종결 시 추정 유통 상한 대비 {label} · 실제 비율 미확인</span>'+page[end:]
    return page


def output(batch,store):
    supply,page=share_scenarios.output(batch,store)
    book=collect(batch,supply,store.root/"raw")
    page=ratios(page,book,supply)
    marker='<h2>발행 주식과 추가 발행 가정</h2>'
    check(page.count(marker)==1,"D16 template")
    return book,page.replace("</style>",STYLE+"</style>",1).replace(marker,panel(book)+marker,1)


if __name__=="__main__":
    source,root,destination=map(Path,sys.argv[1:])
    book,page=output(json.loads(source.read_bytes()),Store(root))
    destination.write_text(page,encoding="utf8")
    print(json.dumps(book,ensure_ascii=False,indent=2))
