"""Extract bounded evidence from an authenticated current report and its EX-99s."""
import re

# Labels describe filing events only. No automatic directional trading calls.
EVENTS = [
 ('상장','상장폐지 결정 통지 언급',r'received (?:a |an )?(?:staff )?(?:delisting determination|determination (?:letter|notice) [^.]{0,120}\bdelist\b)','거래소가 상장폐지 결정을 통지했다는 내용입니다. 이의 신청 여부와 실제 거래 정지일은 따로 확인해야 합니다.'),
 ('상장','나스닥 요건 회복 언급',r'(?:regained|regains) compliance with (?:the )?nasdaq','나스닥 기준을 다시 충족했다는 내용입니다. 어떤 요건을 회복했는지 확인하세요.'),
 ('상장','최저 주가 기준 미달 통지 언급',r'(?:received (?:a |an )?(?:written )?(?:notification|notice|letter)|notice of (?:non.compliance|deficiency))[^;!?]{0,300}?(?:minimum (?:closing )?bid price|bid price requirement)','최저 주가 요건에 관한 미달 통지 문구가 있습니다. 개선 기한과 연장 여부를 확인하세요.'),
 ('공급','주식 발행·매각 완료 언급',r'\b(?:issued and sold|sold and issued) (?:an aggregate of |a total of )?[\d,]+ (?:shares of (?:its |the company.s )?(?:class [a-z] )?(?:common|preferred) stock|(?:class [a-z] )?(?:ordinary|common|preferred) shares)\b','회사가 주식을 발행해 팔았다고 적었습니다. 발행일과 수량, 투자자가 바로 매도할 수 있는지 확인하세요.'),
 ('조달','증권 모집 마감 언급',r'\b(?:closed|completed|announce[sd]? (?:the )?(?:closing|completion) of) (?:its |an? |the )?(?:[\d$,.]+ (?:million )?)?(?:underwritten |registered |direct )*(?:public offering|direct offering|private placement)\b','증권 모집을 마쳤다는 표현이 있습니다. 수수료를 뺀 실제 유입액과 함께 발행한 워런트가 있는지 확인하세요.'),
 ('조달','증권 매매계약 체결 언급',r'\b(?:entered into|executed) (?:an? |the )?(?:definitive )?(?:securities|stock|share) purchase agreement\b','증권을 사고파는 계약을 맺었습니다. 회사가 주식을 새로 발행하는지, 기존 주주끼리 거래하는지 확인하세요.'),
 ('조달','대출·신용 계약 체결 언급',r'\b(?:entered into|executed) (?:an? |the )?(?:new |senior |secured |revolving |term )*(?:credit|loan|credit facility) agreement\b','돈을 빌릴 수 있는 계약을 맺었습니다. 한도와 실제 차입액을 구분하고 이자와 만기를 확인하세요.'),
 ('계약','사업 계약 체결 언급',r'\b(?:entered into|signed|executed) (?:an? |the )?(?:new |exclusive |definitive |multi.year |strategic )*(?:supply|distribution|licens(?:e|ing)|collaboration|commercial|service[s]?|manufacturing|capacity reservation) agreement\b','사업 계약을 맺었다는 내용입니다. 확정 주문액이나 대금 수령 여부를 확인하기 전에는 계약 규모 전체를 매출로 볼 수 없습니다.'),
]
ITEMS=[
 ('3.01','상장','상장 요건·상장폐지 관련 보고','거래소 요건이나 상장 상태에 관한 항목입니다. 미달 통보, 요건 회복, 자진 상장폐지 중 어느 경우인지 본문을 확인하세요.'),
 ('3.02','공급','미등록 지분증권 판매 보고','등록 절차를 거치지 않은 지분증권 판매에 관한 항목입니다. 증권 종류와 주식 전환 조건, 재판매 제한을 확인하세요.'),
 ('2.03','재무','채무 부담 관련 보고','회사에 직접 생긴 채무나 다른 거래에 따라 떠안게 된 의무에 관한 항목입니다. 금액과 상환 조건을 확인하세요.'),
 ('1.02','계약','주요 계약 종료 보고','중요 계약이 끝났습니다. 종료 사유와 위약금, 매출에 미치는 영향을 확인하세요.'),
 ('1.01','계약','주요 계약 체결·변경 보고','중요한 계약을 맺거나 조건을 바꾼 내용입니다. 계약 상대방과 회사가 돈을 받는 쪽인지 지급하는 쪽인지 확인하세요.'),
 ('5.07','주총','주주 표결 결과 보고','주주가 투표한 안건에 관한 보고입니다. 가결된 안건과 실제 시행일을 구분하세요.'),
 ('5.02','인사','이사·임원 인사 또는 보상 보고','이사나 임원의 인사 또는 보상에 관한 항목입니다. 해당 인물과 적용일을 확인하세요.'),
]
def extract(form,parts):
    found={}
    for name,t in parts:
        for cat,title,pat,body in EVENTS:
            for m in re.finditer(pat,t,re.I):
                prefix=t[max(0,m.start()-125):m.start()]
                if re.search(r'\b(?:not|never|if|unless|may|might|could|previously|prior|proposed|expected|intends?|plans?|failed|hypothetical|would|whether|upon|neither|no longer)\b',prefix,re.I):continue
                quote=t[max(0,m.start()-60):m.end()+100]
                if '최저' in title and not re.search(r'deficien|non.complian|below|not (?:in |meet|satisf)|fail(?:ure|ed)|less than',quote,re.I):continue
                if '요건 회복' in title and re.search(r'not|never|whether',prefix[-25:].lower()):continue
                found.setdefault(title,(cat,body,name,quote))
                break
    if form=='8-K':
        headings={'3.01':'notice|delisting|continued','3.02':'unregistered','2.03':'creation|direct','1.02':'termination','1.01':'entry|material','5.07':'submission','5.02':'departure|appointment|election'}
        for number,cat,title,body in ITEMS:
            if any(v[0]==cat for v in found.values()):continue
            t=parts[0][1]
            m=re.search(r'\bItem\s+'+re.escape(number)+r'\b[\s.:–—-]*(?:'+headings[number]+r')\b',t,re.I)
            if not m or re.search(r'\b(?:under|see|in|of|to|with|this|pursuant to)\s*$',t[:m.start()],re.I):continue
            if found and number in ('5.02','5.07'):continue
            if number=='1.01' and any(k.endswith('계약 체결 언급') for k in found):continue
            found[title]=(cat,body,parts[0][0],t[m.start():m.end()+135])
    if not found:return None
    ordered=sorted(found,key=lambda k:['상장','공급','조달','재무','계약','주총','인사'].index(found[k][0]))[:4]
    facts=[]
    for title in ordered:
        cat,body,name,quote=found[title]
        facts.extend([['확인 문서',name+' · '+title],[title+' 원문',quote]])
    summary=' '.join(found[k][1] for k in ordered)
    if any(k.endswith('언급') for k in ordered):summary+=' 과거 거래가 포함될 수 있어 발생일을 확인하세요.'
    return found[ordered[0]][0],' · '.join(ordered[:2]),summary,facts
