"""Conditional issuance at a verified closing. No live float or price inference."""
import json
import sys
from html import escape as h
from math import ceil
from pathlib import Path

import deal_links
import note_history
from contracts import timestamp
from transport import Store, check
from warrant_lab import positive


def offering(item, closing):
    v = closing["values"]
    units, issued, included, remaining = (item[k] for k in ("units","issued","included","remaining"))
    check(all(type(x) is int and x>=0 for x in (units,issued,included,remaining))
          and units>0 and included<=issued and issued+remaining==units
          and int(v["shares"].replace(",",""))==units and int(v["issued"].replace(",",""))==issued,
          "invalid closing allocation")
    strike, floor, factor = map(positive,(v["strike"],item["floor"],v["factor"]))
    check(floor<=strike and positive(v["floor"])==floor and item["sources"][-1]==closing["source"]
          and item["symbol"]==closing["symbol"] and item["known"]==closing["known"], "terms")
    cases = []
    for reset,price in [(False,strike),(True,floor)]:
        for alternate,multiplier in [(False,1),(True,factor)]:
            shares = units*strike*multiplier/price
            check(shares.denominator==1,"unverified fractional treatment")
            common = int(shares)
            if reset:
                ref = item["scenarios"]["alternative" if alternate else "cash"]
                check(common==ref,"prospectus mismatch")
            cases.append(dict(reset=reset,alternative=alternate,common=common,
                              additional_with_pre=common+remaining,
                              additional_without_pre=common))
    return dict(kind="offering",symbol=item["symbol"],sources=item["sources"],
                known=item["known"],filed=closing["filed"],issued=issued,
                direct=issued-included,early=included,remaining_pre=remaining,
                initial_price=v["strike"],floor=item["floor"],cases=cases)


def conversion_example(amount, price):
    # One conversion, before holder limits. Never infer amount from original face.
    return ceil(positive(amount)/positive(price))


def note(item, row, cache):
    first, v = item["versions"]
    check(v["source"]==row["source"] and v["digest"]==row["digest"]
          and note_history.identity(first)==note_history.identity(v), "wrong note")
    _, exhibit = deal_links.inspect(row,cache)
    text, meta = exhibit("EX-4.1")
    check(meta["url"]==v["exhibit"] and "such Conversion Amount by (y) the Conversion Price" in text
          and "round such fraction of an Ordinary Share up to the nearest whole share" in text
          and "issuance shall be at the Floor Price" in text and "Cash True-up Amount" in text,
          "conversion mechanics")
    price = deal_links.one(r"“Conversion Price” means, as of any Conversion Date .{1,100}?"
                           r"other date of determination, \$(\d+\.\d+), subject to adjustment",text)
    check(positive(price)>=positive(v["floor"]),"unrecognized conversion basis")
    amount = 100000
    return dict(kind="note",symbol=item["symbol"],sources=[first["source"],v["source"]],
                known=v["known"],filed=v["filed"],outstanding_usd=None,actual_shares=None,
                example_usd=amount,base=price,floor=v["floor"],
                base_example=conversion_example(amount,price),
                floor_example=conversion_example(amount,v["floor"]))


def ledger(deals, history, rows, cache):
    index = {r["source"]:r for r in rows}
    check(len(rows)==len(index),"duplicate accession")
    used, results = set(), []
    pending = dict(deals["pending"])
    pending.update((r["source"],r["reason"]) for r in history["pending"])
    for item in deals["linked"]+history["linked"]:
        if item.get("type")=="amendment":
            continue  # Same amendment is verified with its original by D15.
        is_offer = item.get("type")=="offering"
        ids = item["sources"] if is_offer else [v["source"] for v in item["versions"]]
        check(len(ids)==len(set(ids))==2 and not used.intersection(ids),"overlapping evidence")
        used.update(ids)
        row = index[ids[-1]]
        try:
            results.append(offering(item,row) if is_offer else note(item,row,cache))
        except ValueError as error:
            for acc in ids:
                if acc in index:
                    pending[acc]=str(error)
    covered = {a for r in results for a in r["sources"] if a in index}
    check(not covered.intersection(pending) and set(pending)<=index.keys(),"coverage")
    return dict(mode="retrospective",transactions=sorted(results,key=lambda r:timestamp(r["known"]),reverse=True),
                covered_filings=len(covered),pending=pending,
                outside_scope=sorted(index.keys()-covered-pending.keys()))


def controls(r, i):
    prefix = f"case{i}"
    def pair(group, labels):
        return '<div class="switch">' + "".join(
            f'<input type="radio" name="{prefix}{group}" id="{prefix}{group}{j}" '
            f'{"checked" if not j else ""}><label for="{prefix}{group}{j}">{h(s)}</label>'
            for j,s in enumerate(labels)) + '</div>'
    options = (pair("p",[f'최초 ${r["initial_price"]}',f'하한 ${r["floor"]}'])+
               pair("a",["현금 행사","대체 무현금"])+pair("w",["선납형 전량 행사","선납형 미행사"]))
    css, outputs = [], []
    for case in r["cases"]:
        for skip in (0,1):
            code = f'{int(case["reset"])}{int(case["alternative"])}{skip}'
            selector = "".join(f':has(#{prefix}{g}{n}:checked)' for g,n in zip("paw",code))
            css.append(f'.scenario{selector} .v{code}{{display:block}}')
            extra = case["additional_without_pre" if skip else "additional_with_pre"]
            pre = 0 if skip else r["remaining_pre"]
            outputs.append(f'<div class="estimate v{code}">추가 발행 가정 <strong>{extra:,}주</strong>'
                           f'일반 {case["common"]:,}주 + 선납형 {pre:,}주</div>')
    return options+'<div aria-live="polite">'+"".join(outputs)+'</div>', "".join(css)


STYLE = """
.scenario{border-radius:16px;background:#122638;padding:17px;margin-bottom:14px;font-size:14px}
.scenario b{font-size:18px}.scenario p{margin:8px 0;color:#c7d8e9}.scenario small{color:#b6c9db;font-size:13px}
.switch{display:flex;gap:6px;margin-top:6px}.switch label{flex:1;background:#203b51;text-align:center;
padding:11px 3px;border-radius:9px;font-size:13px;font-weight:650}.switch input:checked+label{background:#8cead4;color:#0b2532}
.estimate{display:none;color:#c1d9ed;background:#091b2a;border-radius:12px;padding:14px;margin:10px 0;font-size:13px}
.estimate strong{display:block;font-size:26px;color:#8cead4;font-variant-numeric:tabular-nums}
.scenario .confirmed{color:#fff;font-size:19px;font-weight:700}
@supports not selector(:has(*)){.scenario .switch{display:none}.scenario .v000{display:block}.scenario .v000:before{content:"최초 가격 · 현금 행사 · 선납형 전량 행사";display:block}}
"""


def panel(book):
    blocks, css = [], STYLE
    for i,r in enumerate(book["transactions"]):
        label = f'<b>{h(r["symbol"])}</b>　<small>{h(r["filed"])} 공시</small>'
        if r["kind"]=="offering":
            inputs, rules = controls(r,i)
            css += rules
            body = f'''<p class="confirmed">종결 시 발행 {r["issued"]:,}주</p>
<p>직접 발행 {r["direct"]:,}주 + 선납형 사전 행사 {r["early"]:,}주</p>
<p>일반 워런트 전량 행사 시나리오</p>{inputs}
<small>종결 시 발행분은 제외했습니다. 하한 도달과 실제 행사 여부는 미확인입니다. 각 경우를 합산하지 마세요.</small>'''
        else:
            body = f'''<p class="confirmed">전환사채 잔액 미확인</p>
<p>병합 후 전환 대상액 ${r["example_usd"]:,}를 한 번에 주식으로 지급한다고 가정했습니다.</p>
<p>계약상 기준가 ${h(r["base"])} 적용 시 {r["base_example"]:,}주<br>
하한 ${h(r["floor"])} 적용 조건 충족 시 {r["floor_example"]:,}주</p>
<small>실제 전환량과 최대 발행량은 미산정입니다. 보유 한도와 현금 차액 정산은 계산에서 제외했습니다.</small>'''
        blocks.append('<div class="scenario">'+label+body+'</div>')
    intro = (f'<h2>발행 주식과 추가 발행 가정</h2><p>공시 {book["covered_filings"]}건 반영 · '
             f'보류 {len(book["pending"])}건 · 계산 대상 외 {len(book["outside_scope"])}건<br>'
             '각 거래의 공시 시점 기준입니다. 현재 유통량과 매도 가능량은 미확인입니다.</p>')
    return intro+"".join(blocks), css


def output(batch, store):
    history, page = note_history.output(batch,store)
    rows = batch["reports"]
    deals = deal_links.build(rows,store.root/"raw")
    book = ledger(deals,history,rows,store.root/"raw")
    block, rules = panel(book)
    marker = '<aside class="deals">'
    check(marker in page and "</style>" in page,"feed template")
    return book,page.replace("</style>",rules+"</style>",1).replace(marker,block+marker,1)


if __name__=="__main__":
    source, root, destination = map(Path,sys.argv[1:])
    book, page = output(json.loads(source.read_bytes()),Store(root))
    destination.write_text(page,encoding="utf8")
    print(json.dumps(book,ensure_ascii=False,indent=2))
