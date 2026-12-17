"""Conservative primary-document supply screen. Preserve quotes, never total overlapping amounts."""
import re, time, os, json, sys, hashlib
from html.parser import HTMLParser
from pathlib import Path
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from filing_reader import need

REG={'S-1','S-3','F-1','F-3'}
FORMS=REG|{'424B3','424B5','8-K','6-K'}
MAX=8*1024*1024
class Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hidden=0
        self.parts=[]
    def handle_starttag(self,t,a):
        if t in ('script','style','ix:header','ix:hidden','head'):self.hidden+=1
        if t in ('p','div','br','td','tr','li'):self.parts.append(' ')
    def handle_endtag(self,t):
        if t in ('script','style','ix:header','ix:hidden','head'):self.hidden=max(0,self.hidden-1)
    def handle_data(self,d):
        if not self.hidden:self.parts.append(d)

def primary(a,r,raw):
    header,sep,body=raw.partition(b'</SEC-HEADER>')
    need(sep and len(header)<150000)
    h=header.decode('latin1')
    for key,value in [('ACCESSION NUMBER',a),('CONFORMED SUBMISSION TYPE',r['form']),('FILED AS OF DATE',r['filed'])]:
        need(re.search('^'+key+r':[ \t]*'+re.escape(value)+r'\s*$',h,re.M))
    need([int(x) for x in re.findall(r'CENTRAL INDEX KEY:\s*(\d+)',h)]==[r['cik']])
    doc=body.split(b'<DOCUMENT>',1)[1].partition(b'</DOCUMENT>')[0]
    need(b'</DOCUMENT>' in body and len(doc)<=MAX)
    meta,_,data=doc.partition(b'<TEXT>')
    need(re.search(rb'^<TYPE>'+re.escape(r['form'].encode())+rb'\s*$',meta,re.M))
    need(b'</TEXT>' in data)
    p=Text()
    p.feed(data.split(b'</TEXT>')[0].decode('utf-8','replace'))
    p.close()
    text=' '.join(''.join(p.parts).split()).replace('–','-').replace('‑','-')
    need(len(text)>80)
    return text,hashlib.sha256(doc).hexdigest()

Q=r'(?:[1-9]\d{0,2}(?:,\d{3})+|[1-9]\d*)'
SH=r'(?:shares of (?:our |its |the Company.s )?(?:class [a-z] )?common stock|(?:class [a-z] )?(?:ordinary|common) shares)\b'
ISSUE=rf'\b(?:we|the (?:company|issuer)) (?:has |have )?issued (?:and sold )?(?:an aggregate of )?({Q}) {SH}'
RULES=[
 ('ATM',r'\bat[- ]the[- ]market (?:equity |stock |sales )?(?:offerings?|sales?|program|agreement)\b'),
 ('ELOC',r'\bequity (?:line (?:of credit|facility)|purchase facility)|\bELOC\b'),
 ('재매각',r'\bresale (?:by|of)|\bselling (?:stock|share|security)holders? may (?:offer|sell)'),
 ('워런트',r'\b(?:pre[- ]funded |common stock purchase )?warrants?\b'),
 ('전환증권',r'\bconvertible (?:senior |secured |unsecured |subordinated )*(?:notes?|bonds?|debentures?|preferred|debt)\b'),
 ('가격 재조정',r'\b(?:full ratchet|down[- ]round protection|(?:exercise|conversion) price reset|reset (?:of )?(?:the )?(?:exercise|conversion) price)\b'),
 ('변동가',r'\b(?:variable|floating) (?:rate )?(?:conversion|exercise) price|\d+(?:\.\d+)?% of (?:the )?(?:lowest |average |daily )*(?:VWAP|volume.weighted average price)'),
 ('고정가 문구',r'\bfixed (?:exercise|conversion) price'),
 ('행사가·전환가',r'\b(?:exercise|conversion) price (?:of |equal to |is )?\$\s*\d[\d,.]*'),
 ('한도 문구',r'\bup to (?:an aggregate (?:offering |sales? )?price of )?(?:\$\s*[\d,.]+(?: million| billion)?|'+Q+r' (?:class [a-z] )?(?:common |ordinary )?shares)\b')]
def quote(t,m):
    return '…'+t[max(0,m.start()-62):m.end()+85]+'…'

def analyze(a,r,raw):
    f=r['form'].removesuffix('/A')
    need(f in FORMS)
    t,digest=primary(a,r,raw)
    # Avoid classifying old financing history in a prospectus as a new issue.
    event=f in ('8-K','6-K')
    cover=t[:18000] if not event else t[:65000]
    facts=[]
    issued=None
    if event:
        for m in re.finditer(ISSUE,cover,re.I):
            prefix=re.split(r'[.!?;] ',cover[:m.start()])[-1][-160:]
            if re.search(r'\b(if|unless|assuming|whether|example|hypothetical|as though|as if|had|before|prior to)\b',prefix,re.I):continue
            issued=m
            facts.extend([['발행 언급량',m[1]+'주'],['발행 근거',quote(cover,m)]])
            break
    hits={}
    for label,pattern in RULES:
        m=re.search(pattern,cover,re.I)
        if m:hits[label]=quote(cover,m)
    if not issued and event and not (set(hits)-{'한도 문구'}):return None
    kind=('issued57' if issued else 'resale57' if '재매각' in hits else
          'facility57' if {'ATM','ELOC'}&hits.keys() else 'register57' if f in REG else
          'prospect57' if f.startswith('424') else 'terms57')
    marks=[k for k in hits if k not in ('행사가·전환가','한도 문구')]
    if marks:facts.append(['본문 키워드',' · '.join(marks)])
    facts.append(['판독 범위','주요 문서 앞부분 · 첨부 제외'])
    facts.extend([k+' 원문',v] for k,v in hits.items())
    return dict(kind=kind,facts=facts,cik=r['cik'],form=r['form'],filed=r['filed'],sha256=digest)

def fetch(a,r):
    need(re.fullmatch(r'\d{10}-\d{2}-\d{6}',a))
    u=f"https://www.sec.gov/Archives/edgar/data/{int(r['cik'])}/{a.replace('-','')}/{a}.txt"
    time.sleep(.5)
    with urlopen(Request(u,headers={'User-Agent':need(os.environ['SEC_USER_AGENT'].strip())}),timeout=12) as f:
        raw=bytearray()
        while len(raw)<MAX:
            part=f.read(65536)
            if not part:break
            start=len(raw)-12
            raw.extend(part)
            if raw.find(b'</DOCUMENT>',max(start,0))>=0:break
        return bytes(raw)

def enrich(data,get=fetch):
    start=time.monotonic()
    todo=[(a,r) for a,r in data['rows'].items() if r['form'].removesuffix('/A') in FORMS and 'analysis' not in r and not r.get('screen57') and r.get('tries57',0)<3]
    todo.sort(key=lambda x:(x[1].get('tries57',0),-int(x[1]['filed'])))
    count=errors=0
    for a,r in todo[:30]:
        if time.monotonic()-start>65:break
        try:
            result=analyze(a,r,get(a,r))
            if result:r['analysis']=result;count+=1
            else:r['screen57']=True
        except Exception as e:
            errors+=1
            if isinstance(e,HTTPError) and e.code in (403,429):break
            r['tries57']=r.get('tries57',0)+1
    print('Supply reports added',count,'deferred attempts',errors)
    return data

if __name__=='__main__':
    path=Path(sys.argv[1])
    tmp=path.with_suffix('.tmp')
    tmp.write_text(json.dumps(enrich(json.loads(path.read_bytes())),sort_keys=True,indent=1,ensure_ascii=False)+'\n')
    tmp.replace(path)
