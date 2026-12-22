"""Read primary filing and EX-99 news. Only signed-off accession-specific notes carry editorial judgments."""
import hashlib,json,os,re,sys,time
from pathlib import Path
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from xml.etree import ElementTree as ET
import material64
import supply_screen57 as supply
from filing_reader import need
FORMS=supply.FORMS|{'425','EFFECT','DEF 14A','DEFA14A','PRE 14A','S-8','10-K','10-Q','20-F','40-F','6-K','SC 13G','SCHEDULE 13G','SCHEDULE 13D','NT 10-K','NT 10-Q'}
RULES=[
 ('재무','법원 회생 절차 관련 발표',r'filed (?:voluntary )?petitions? (?:for relief )?under chapter 11|prepackaged chapter 11 plan'),
 ('상장','나스닥 상장 요건 회복 발표',r'(?:has |have )?regained compliance with nasdaq|regains compliance with nasdaq'),
 ('상장','주가 요건 미달 통보',r'notice of (?:non.compliance|deficiency).{0,80}minimum bid price'),
 ('병합','주식병합 발표',r'(?:announces?|will effect|to effect|approved).{0,55}(?:reverse (?:stock|share) split|share consolidation)'),
 ('임상','임상시험 시작 허가 발표',r'(?:receives?|received) FDA (?:clearance|approval) to (?:initiate|begin|start)'),
 ('임상','임상시험 신청서 제출',r'submits? (?:an )?(?:IND\b|investigational new drug)'),
 ('임상','시험 참가자 모집 완료',r'completes? (?:patient )?enrollment|completed (?:patient )?enrollment'),
 ('공급','공모 가격 발표',r'(?:announces?|announced) (?:the )?pricing of .{0,110}offering'),
 ('매입','자사주 매입 계획 발표',r'(?:approved|announces?|authorized) (?:a )?(?:new )?(?:share|stock) repurchase program'),
 ('배당','배당 결정 발표',r'(?:announces?|declared) (?:a )?(?:quarterly |annual |special |preferred stock |fourth quarter \d+ )?(?:cash )?dividend'),
 ('합병','구속력 없는 합병 의향서',r'non.binding letter of intent to (?:merge|combine)'),
 ('합병','인수 완료 발표',r'(?:announces?|announced) (?:the )?(?:completion|closing) of (?:the )?acquisition'),
 ('인사','경영진 사임·퇴임 관련 공시',r'(?:decision to step down|resigned (?:from|as)|announces retirement of)'),
 ('주총','주주총회 결과 공개',r'(?:poll results of the EGM|results of (?:its |the )?(?:\d+ )?(?:annual|extraordinary) general meeting)'),
 ('주총','주주총회 개최 안내',r'notice of (?:the )?(?:annual|extraordinary|special) (?:general )?meeting'),
 ('실적','실적 발표',r'(?:reports?|announces?) .{0,75}(?:financial results|quarter.{0,20}results)|results of operations and financial condition'),
 ('설명','투자자 대상 설명자료',r'(?:investor (?:presentation|day)|corporate presentation)')]
def check_header(a,r,raw):
    h,sep,_=raw.partition(b'</SEC-HEADER>')
    need(sep and len(h)<150000)
    h=h.decode('latin1')
    for key,v in [('ACCESSION NUMBER',a),('CONFORMED SUBMISSION TYPE',r['form']),('FILED AS OF DATE',r['filed'])]:
        need(re.search('^'+key+r':[ \t]*'+re.escape(v)+r'\s*$',h,re.M))
    need(set(map(int,re.findall(r'CENTRAL INDEX KEY:\s*(\d+)',h)))=={r['cik']})
    return h
def report(r,digest,category,title,summary,evidence,signal='유보',facts=None):
    return dict(cik=r['cik'],form=r['form'],filed=r['filed'],sha256=digest,kind='news59',category=category,title=title,summary=summary,signal=signal,facts=facts or [['근거 원문',evidence]])
# Only apply these evidence rules after the existing readers decline.
REVIEW72={'6-K','8-K','S-8','DEFA14A','425'}
HEADINGS72=[
 ('1.03','Bankruptcy or Receivership','재무','파산·법정관리 관련 보고','법원 절차와 관련된 공시입니다. 신청 주체와 기존 주식의 처리 방식을 확인하세요.'),
 ('2.01','Completion of Acquisition or Disposition of Assets','합병','자산 취득·처분 완료 보고','자산을 사거나 파는 거래가 완료됐습니다. 회사가 지급하거나 받은 금액을 확인하세요.'),
 ('2.04','Triggering Events That Accelerate or Increase','재무','채무 조기 상환·부담 증가 관련 보고','빚을 더 일찍 갚거나 부담이 커질 수 있는 사건을 보고했습니다. 상환 기한과 금액을 확인하세요.'),
 ('2.06','Material Impairments','재무','자산 가치 손상 관련 보고','회계상 자산 가치를 낮추는 내용입니다. 손실 규모와 실제 현금 지출을 구분하세요.'),
 ('3.03','Material Modification to Rights','보고','증권 보유자 권리 변경 보고','증권 보유자의 권리가 바뀌었습니다. 어떤 종류의 증권에 적용되는지 확인하세요.'),
 ('4.01','Changes in Registrant.s Certifying Accountant','보고','외부 감사인 변경 보고','회계 감사를 담당하는 곳이 바뀌었습니다. 교체 사유와 회계 처리에 관한 이견이 있었는지 확인하세요.'),
 ('4.02','Non-Reliance on Previously Issued','재무','기존 재무제표·감사 결과 신뢰성 관련 보고','이전 재무제표나 감사 결과를 그대로 사용하기 어려울 수 있습니다. 대상 기간과 수정 범위를 확인하세요.'),
 ('5.03','Amendments to Articles of Incorporation or Bylaws','보고','정관 또는 결산기 관련 변경 보고','정관이나 결산기 변경 관련 항목입니다. 바뀐 조항과 적용일을 확인하세요.')]
EXTRA72=[
 ('인사','경영진 선임 발표',r'\b(?:appoints|has appointed|announces (?:the )?appointment of)\b[^;!?]{0,95}?\b(?:CEO|CFO|chief (?:executive|financial) officer)\b','새 경영진을 선임한다는 발표입니다. 취임일과 기존 경영진의 역할을 확인하세요.'),
 ('주총','주주총회 결과 발표',r'\b(?:announces?|reports?) (?:the )?(?:voting )?results of (?:its |the )?(?:\d{4} )?(?:annual |special |extraordinary )?(?:general meeting|meeting of (?:stock|share)holders)','주주총회 결과를 발표했습니다. 각 안건이 통과됐는지와 실제 시행일을 구분하세요.'),
 ('실적','중간·연결 재무제표 공개',r'\b(?:unaudited (?:condensed )?(?:interim )?consolidated|condensed interim consolidated) (?:financial statements|balance sheets|statements of (?:operations|financial position|income|loss))','그룹 전체의 재무제표가 포함돼 있습니다. 대상 기간과 현금 잔액, 손익을 확인하세요.'),
 ('매입','자사주 매입 내역 보고',r'\b(?:company|issuer|we) (?:has |have )?repurchased (?:a total of |an aggregate of )?[\d,]+ (?:of its )?(?:class [ab] )?(?:ordinary |common )?shares\b','회사가 자사주를 매입한 내역을 공개했습니다. 매입 시점과 소각 여부는 별도 확인이 필요합니다.'),
 ('합병','기업 결합 완료 발표',r'\b(?:announces?|announced) (?:the )?(?:successful )?(?:completion|closing) of (?:the |its )?(?:business combination|merger)\b','기업 결합을 마쳤다는 발표입니다. 결합 뒤 주식 수와 거래 종목 코드를 확인하세요.'),
 ('배당','배당 기준일·지급 정보',r'\b(?:dividend of (?:US)?\$[\d.]+ per (?:ordinary |common )?share|dividend will be paid on)\b','배당 금액이나 지급일이 언급됐습니다. 주식 종류와 배당받을 수 있는 기준일을 확인하세요.'),
 ('조달','조달 계획 철회 발표',r'\b(?:announces?|announced) (?:the )?(?:withdrawal|cancellation) of (?:its |the )?(?:proposed )?(?:public offering|private placement)\b','이번 자금 조달 계획을 철회했다는 발표입니다. 다른 방식으로 자금을 조달할 계획이 있는지 확인하세요.')]
def fallback72(r,digest,parts):
    form=r['form'].removesuffix('/A')
    if form not in REVIEW72 or parts[0][0]!=r['form']:return None
    def result(cat,title,body,name,t,m):
        excerpt=t[max(0,m.start()-40):m.end()+100]
        return report(r,digest,cat,title,body,'',facts=[['확인 문서',name],['근거 원문',excerpt]])
    name,t=parts[0]
    if form=='S-8':
        m=re.search(r'\b(?:equity (?:incentive|compensation)|employee stock purchase|stock option|share incentive|omnibus incentive|stock incentive|long.term incentive) plan\b',t[:5500],re.I)
        if m:return result('공급','직원·임원 보상 등 주식 제도 등록','보상이나 주식 매입 제도와 관련해 증권을 등록했습니다. 등록만으로 주식이 모두 발행되거나 매도된 것은 아닙니다.',name,t,m)
        return None
    if form=='8-K':
        for num,heading,cat,title,body in HEADINGS72:
            for m in re.finditer(r'\bItem\s+'+re.escape(num)+r'[.\s:–—-]+'+heading+r'\b',t,re.I):
                if not re.search(r'\b(?:see|under|in|of|to|this|with|pursuant to)\s*$',t[:m.start()],re.I):
                    return result(cat,title,body,name,t,m)
    for name,t in sorted(parts,key=lambda x:not x[0].startswith('EX-99')):
        for cat,title,pattern,body in EXTRA72:
            for m in re.finditer(pattern,t,re.I):
                if re.search(r'\b(?:not|no|never|if|unless|might|could|would|may be|previously|proposed|expected|intends?|failed|whether|will announce|plans? to|subject to)\b',t[max(0,m.start()-75):m.end()+30],re.I):continue
                return result(cat,title,body+' 발생일과 공시일은 다를 수 있습니다.',name,t,m)
    return None

def analyze(a,r,raw):
    h=check_header(a,r,raw)
    f=r['form'].removesuffix('/A')
    digest=hashlib.sha256(raw).hexdigest()
    if f=='EFFECT':
        m=need(re.search(rb'<XML>(.*?)</XML>',raw,re.S))[1].strip()
        need(b'<!DOCTYPE' not in m.upper())
        tree=ET.fromstring(m)
        for el in tree.iter():el.tag=el.tag.split('}')[-1]
        def val(k):return need(tree.findtext('.//'+k,'').strip())
        need(val('submissionType')=='EFFECT' and val('testOrLive')=='LIVE' and int(val('cik'))==r['cik'])
        form,num,date=tree.findtext('.//form') or val('effectiveData/submissionType'),val('fileNumber'),val('finalEffectivenessDispDate')
        need(re.fullmatch(r'[A-Z0-9 /-]{1,20}',form) and re.fullmatch(r'[\d-]+',num))
        return report(r,digest,'효력',form+' 등록 효력 발생',date+'에 '+form+' 서류에 효력이 생겼습니다. '+('기존 등록 내용을 고친 서류입니다. 변경 범위는 수정본에서 확인해야 합니다.' if form=='POS AM' else '실제로 주식을 몇 주 팔았는지, 회사에 얼마가 들어왔는지는 이 통지만으로 알 수 없습니다.'),'','중립',[['효력 발생일',date],['대상 서류',form],['등록 번호',num]])
    parts=[]
    for i,d in enumerate(raw.split(b'<DOCUMENT>')[1:24]):
        meta,sep,data=d.partition(b'<TEXT>')
        typ=re.search(rb'^<TYPE>([^\r\n]+)',meta,re.M)
        if not typ or not sep:continue
        name=typ[1].strip().decode('ascii')
        if i==0:need(name==r['form'])
        elif not name.startswith('EX-99'):continue
        if b'begin 644 ' in data[:160]:continue
        parser=supply.Text()
        parser.feed(data[:350000].split(b'</TEXT>')[0].decode('utf8','replace'))
        t=' '.join(''.join(parser.parts).replace('\u200b',' ').split())
        parts.append((name,t[:9000] if i==0 else t[:1800]))
    if not parts:return None
    if f in ('10-K','10-Q','20-F','40-F'):
        m=re.search(r'CONFORMED PERIOD OF REPORT:\s*(\d{8})',h)
        if m:
            d=m[1];date=d[:4]+'-'+d[4:6]+'-'+d[6:]
            title=('분기' if f=='10-Q' else '연간')+' 보고서 제출'
            return report(r,digest,'보고',title,date+' 결산 기준으로 사업과 재무 상태를 보고했습니다. 매출과 손익의 증감은 아직 계산하지 않았습니다.',m[0])
    details=None
    if f in ('8-K','6-K'):
        details=material64.extract(f,parts)
        if details:
            dcat,dtitle,summary,facts=details
    for cat,title,pat in RULES:
        if f in ('8-K','6-K') and cat=='상장':continue
        for name,t in sorted(parts,key=lambda x:not x[0].startswith('EX-99')):
            for match in re.finditer(pat,t,re.I):
                if re.search('not |unless |if |previously |failed to ',t[max(0,match.start()-65):match.start()],re.I):continue
                excerpt=t[max(0,match.start()-35):match.end()+120]
                if details:
                    facts=[['확인 문서',name],['근거 원문',excerpt]]+facts
                    if cat in ('재무','실적','병합','공급') or (dcat in ('인사','주총') and cat!=dcat):
                        return report(r,digest,cat,title,title+' 관련 문구가 있습니다. 함께 확인할 내용입니다. '+summary,'',facts=facts)
                    return report(r,digest,dcat,dtitle,summary,'',facts=facts)
                return report(r,digest,cat,title,('첨부 발표자료' if name.startswith('EX-99') else '공시 본문')+'에서 ‘'+title+'’ 관련 문구를 찾았습니다. 조건과 적용 시점은 원문 확인이 필요합니다.',excerpt,facts=[['확인 문서',name],['근거 원문',excerpt]])
    if details:return report(r,digest,dcat,dtitle,summary,'',facts=facts)
    return fallback72(r,digest,parts)
def fetch(a,r):
    need(re.fullmatch(r'\d{10}-\d{2}-\d{6}',a))
    u=f"https://www.sec.gov/Archives/edgar/data/{int(r['cik'])}/{a.replace('-','')}/{a}.txt"
    time.sleep(.4)
    with urlopen(Request(u,headers={'User-Agent':need(os.environ['SEC_USER_AGENT'].strip())}),timeout=12) as f:
        return f.read(8000000)
def enrich(data,get=fetch,verified=None):
    if verified is None:verified=json.loads(Path(__file__).with_name('reports59.json').read_bytes())
    start=time.monotonic()
    todo=[]
    backlog=[]
    for a,r in data['rows'].items():
        v=verified.get(a)
        if v and all(v[k]==r[k] for k in ('form','filed','cik')):
            r['analysis']=v
        if r['form'].removesuffix('/A') in FORMS and not r.get('analysis') and not r.get('screen59') and r.get('tries59',0)<3:todo.append((a,r))
        elif (r['form'].removesuffix('/A') in REVIEW72 and r.get('screen59')=='manual'
              and not r.get('analysis') and r.get('review72',0)<3):
            backlog.append((a,r))
    todo.sort(key=lambda z:(z[1].get('tries59',0),z[1]['first_seen']))
    added=failed=0
    backlog.sort(key=lambda z:(z[1].get('review72',0),-int(z[1]['filed'])))
    queue=todo[:90]+backlog[:min(15,max(0,90-len(todo)))]
    for a,r in queue:
        if time.monotonic()-start>125:break
        try:
            raw=get(a,r)
            result=analyze(a,r,raw)
            if r['form'].removesuffix('/A') in supply.FORMS and b'</DOCUMENT>' in raw:
                try:screen=supply.analyze(a,r,raw)
                except (ValueError,IndexError):screen=None
                if screen and result:result['facts'].extend(screen['facts'])
                elif screen:result=screen
            if r['form'].removesuffix('/A') in ('8-K','6-K'):r['review64']=3
            if r['form'].removesuffix('/A') in REVIEW72:r['review72']=3
            if result:
                r.pop('screen59',None)
                r['analysis']=result
                added+=1
            else:r['screen59']='manual'
        except Exception as exc:
            failed+=1
            if isinstance(exc,HTTPError) and exc.code in (403,429):break
            key='review72' if r.get('screen59') else 'tries59'
            r[key]=r.get(key,0)+1
    print('Events added',added,'backlog',len(todo),'deferred',failed)
    return data
if __name__=='__main__':
    path=Path(sys.argv[1])
    tmp=path.with_suffix('.tmp')
    tmp.write_text(json.dumps(enrich(json.loads(path.read_bytes())),sort_keys=True,indent=1,ensure_ascii=False)+'\n')
    tmp.replace(path)
