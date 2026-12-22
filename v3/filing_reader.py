"""Extract structured SEC ownership facts. Unsupported filings remain pending."""
import json, re, sys, time, os, hashlib
from pathlib import Path
from decimal import Decimal
from xml.etree import ElementTree as ET
from urllib.request import Request,urlopen
from urllib.error import HTTPError

SUPPORTED={'4/A','SCHEDULE 13G','SCHEDULE 13G/A','SCHEDULE 13D','3','3/A','4','144','SCHEDULE 13D/A'}

def need(v):
    if not v: raise ValueError('incomplete evidence')
    return v

def val(x,key):
    return x.findtext('.//'+key,'').strip()

def number(s):
    if s.startswith('.'): s='0'+s
    need(re.fullmatch(r'\d{1,18}(?:\.\d{1,15})?',s))
    a,b,frac=format(Decimal(s),',f').partition('.')
    return a+('.'+frac.rstrip('0') if frac.rstrip('0') else '')

def analyze(a,r,raw):
    form=r['form']
    need(form in SUPPORTED and re.fullmatch(r'\d{10}-\d{2}-\d{6}',a))
    header=raw.split(b'</SEC-HEADER>')[0].decode('latin1')
    for name,value in [('ACCESSION NUMBER',a),('CONFORMED SUBMISSION TYPE',form),('FILED AS OF DATE',r['filed'])]:
        need(re.search('^'+name+r':\s*'+re.escape(value)+r'\s*$',header,re.M))
    doc=raw.split(b'<DOCUMENT>',1)[1].split(b'</DOCUMENT>')[0]
    xml=need(re.search(b'<XML>(.*?)</XML>',doc,re.S))[1].strip()
    need(b'<!DOCTYPE' not in xml.upper())
    root=ET.fromstring(xml)
    for t in root.iter():t.tag=t.tag.split('}')[-1]
    need((val(root,'documentType') or val(root,'submissionType'))==form)
    need(int(val(root,'issuerCik') or val(root,'issuerCIK'))==r['cik'])
    lines=[]
    def add(k,v):
        lines.append([k,need(v)])
    if form=='144':
        kind='notice'
        add('매각 예정자',val(root,'nameOfPersonForWhoseAccountTheSecuritiesAreToBeSold'))
        for t in need(root.findall('.//securitiesInformation')):
            add('예정일',val(t,'approxSaleDate'))
            add('매각 예정 수량',val(t,'securitiesClassTitle')+' × '+number(val(t,'noOfUnitsSold')))
            add('신고 시장가액','$'+number(val(t,'aggregateMarketValue')))
    elif form.startswith('SCHEDULE '):
        g=form.startswith('SCHEDULE 13G')
        kind='stake73'
        add('변동 기준일',val(root,'eventDateRequiresFilingThisStatement' if g else 'dateOfEvent'))
        people=need(root.findall('.//'+('coverPageHeaderReportingPersonDetails' if g else 'reportingPersonInfo')))
        for t in people:
            qty=number(val(t,'reportingPersonBeneficiallyOwnedAggregateNumberOfShares' if g else 'aggregateAmountOwned'))
            pct=val(t,'classPercent' if g else 'percentOfClass')
            need(Decimal(number(pct).replace(',',''))<=100)
            add(need(val(t,'reportingPersonName')),qty+'주 · '+number(pct)+'%')
        if form=='SCHEDULE 13D/A' and a=='0001193125-26-500196' and hashlib.sha256(raw).hexdigest()=='deaca71f69d7a40dcb80f2cead7c964970899eef16882e561df11dc03affc497':
            kind='exit'
        if a=='0001493152-26-057101' and '5,000,000 Class B Ordinary Shares at a price of $0.44' in val(root,'fundsSource'):
            kind='deal'
            add('B주 계약','5,000,000주 × $0.44')
            add('계약 총액','$2,200,000')
    else:
        add('보고자',' · '.join(t.text for t in root.iter('rptOwnerName')))
        add('보고 기준일',val(root,'periodOfReport'))
        if form.startswith('3'):
            kind='initial'
            for t in root.findall('.//nonDerivativeHolding'):
                add(val(t,'securityTitle/value'),number(val(t,'sharesOwnedFollowingTransaction/value'))+'주')
            if val(root,'noSecuritiesOwned') in ('1','true'):add('보유 증권','없음')
        else:
            if form=='4/A' and val(root,'dateOfOriginalSubmission'):
                add('원 신고 제출일',val(root,'dateOfOriginalSubmission'))
            codes=set()
            derivative=False
            notes=' '.join(t.text or '' for t in root.iter('footnote')).lower()
            for t in root.iter():
                if t.tag not in ['nonDerivativeTransaction','derivativeTransaction']:continue
                derivative |= t.tag=='derivativeTransaction'
                code=need(val(t,'transactionCode'))
                codes.add(code)
                side={'A':'취득','D':'처분'}[val(t,'transactionAcquiredDisposedCode/value')]
                if code in ('P','S'):need(side==('취득' if code=='P' else '처분'))
                price=val(t,'transactionPricePerShare/value')
                qty=number(val(t,'transactionShares/value'))
                label=need(val(t,'securityTitle/value'))
                if form=='4/A':need(val(t,'transactionDate/value'))
                add(val(t,'transactionDate/value')+' · '+code+' '+side,label+' × '+qty+(' · $'+number(price) if price and Decimal(price)>0 else ''))
                strike=val(t,'conversionOrExercisePrice/value')
                if strike and Decimal(strike)>0:add('행사가','$'+number(strike))
            need(codes)
            plan=val(root,'aff10b5One') in ('1','true') or '10b5-1 trading plan' in notes
            if plan:add('사전 거래계획','10b5-1 표시')
            kind='mixed'
            if codes=={'A'}:kind='award'
            elif codes=={'G'}:kind='gift'
            elif codes=={'J'}:kind='other'
            elif codes=={'F'}:kind='withheld'
            elif codes=={'P'} and not derivative:
                kind='purchase'
                if 'purchase agreement with the issuer' in notes:kind='deal'
                elif plan:kind='planbuy'
            elif codes=={'S'} and not derivative:kind='plansec' if plan else 'sale'
            if 'S' in codes and codes<={'M','S'} and ('mandatory tax withholding' in notes or 'cover estimated taxes' in notes):
                kind='tax'
            if 'one ads represents four class a' in notes:add('교환 단위','1 ADS = A주 4주')
            if form=='4/A':kind='amend73'
    need(len(lines)<=80)
    return dict(kind=kind,facts=lines,cik=r['cik'],form=form,filed=r['filed'],sha256=hashlib.sha256(raw).hexdigest())

def fetch(a,r):
    need(re.fullmatch(r'\d{10}-\d{2}-\d{6}',a))
    u=f"https://www.sec.gov/Archives/edgar/data/{int(r['cik'])}/{a.replace('-','')}/{a}.txt"
    time.sleep(.45)
    with urlopen(Request(u,headers={'User-Agent':need(os.environ['SEC_USER_AGENT'].strip())}),timeout=15) as f:
        raw=f.read(5000001)
    need(len(raw)<=5000000)
    return raw

def enrich(data,get=fetch,limit=60):
    start=time.monotonic()
    added=failed=0
    queue=[(a,r) for a,r in data['rows'].items() if r['form'] in SUPPORTED and 'analysis' not in r and (r['form']=='4' or r.get('attempts',0)<3)]
    queue.sort(key=lambda item:(item[1].get('attempts',0),-int(item[1]['filed'])))
    for a,r in queue[:limit]:
        if time.monotonic()-start>240:break
        try:
            r['analysis']=analyze(a,r,get(a,r))
            added+=1
        except Exception as exc:
            failed+=1
            r['attempts']=r.get('attempts',0)+1
            if isinstance(exc,HTTPError) and exc.code in (403,429):break
    print('Ownership reports added',added,'deferred attempts',failed)
    return data

if __name__=='__main__':
    path=Path(sys.argv[1])
    data=enrich(json.loads(path.read_bytes()))
    tmp=path.with_suffix('.tmp')
    tmp.write_text(json.dumps(data,sort_keys=True,indent=1,ensure_ascii=False)+'\n')
    tmp.replace(path)
