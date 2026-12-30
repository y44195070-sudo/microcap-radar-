import re, sys, json, hashlib, html, time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit
from urllib.request import Request,urlopen
from xml.etree import ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
BW='Business Wire'
FEEDS={BW:'https://feed.businesswire.com/rss/home/?rss=G1QFDERJXkJcFVJYWQ==',
       'GlobeNewswire':'https://www.globenewswire.com/RssFeed/orgclass/1/feedTitle/GlobeNewswire%20-%20News%20about%20Public%20Companies',
       'PR Newswire':'https://www.prnewswire.com/rss/news-releases-list.rss'}
def clean(s):
    return ' '.join(re.sub(r'<[^>]*>',' ',html.unescape(s or '')).split())
def classify(t):
    if re.search(r'\b(?:not approved|approval denied|does not|fails to secure|no longer|non.binding|seeking|investigational|withdraws|cancels|terminates)\b',t,re.I):return '판단 보류','부정 또는 제한 문구가 있어요. 진행 상태를 확인하세요.'
    amount=re.search(r'(?:US)?\$\s*([\d,.]+)\s*(million|billion)?\b',t,re.I)
    size=''
    if amount and re.fullmatch(r'\d{1,12}(?:,\d{3})*(?:\.\d{1,6})?',amount[1]):
        dollars=float(amount[1].replace(',',''))*{'million':10**6,'billion':10**9,'':1}[(amount[2] or '').lower()]
        size='제목에 나온 금액은 '+(f'{int(dollars/10000):,}만' if dollars>=10000 and dollars%10000==0 else f'{dollars:,.2f}'.rstrip('0').rstrip('.'))+' 달러예요. '
    t=re.sub(r'\bAcquisition (?:Corp(?:oration)?|Inc|Ltd)\b','',t,flags=re.I)
    rules=[
      (r'\b(?:nasdaq|nyse) halts\b|trading (?:halted|suspended)\b','악재 후보','거래 정지 소식이에요. 정지 사유와 재개 시각을 거래소에서 확인하세요.'),
      (r'\blate filing of\b|\bfailure to timely file\b','악재 후보','보고서 제출이 늦어졌어요. 거래소의 시정 기한과 제출 여부를 확인하세요.'),
      (r'\b(?:amendment|amends)\b.{0,70}\bagreement\b','판단 보류','계약 변경 소식이에요. 달라진 조건을 확인하세요.'),
      (r'\b(?:closing of|closes|completes)\b.{0,70}\b(?:registered direct offering|private placement|public offering)\b','악재 후보',size+'자금 조달을 마쳤다는 발표예요. 실제 발행 주식 수를 확인하세요.'),
      (r'\bannounces\b.{0,70}\bprivate placement\b','악재 후보',size+'일부 투자자를 대상으로 자금을 조달한다고 발표했어요. 발행가와 주식 수를 확인하세요.'),
      (r'\b(?:fails? to meet|failed to meet|did not meet|misses?)\b.{0,55}(?:endpoint|goal)|clinical hold imposed|receives? (?:a )?delisting determination','악재 후보','임상 목표 미달·중단 또는 상장폐지 결정 통지를 확인하세요.'),
      (r'\b(?:pricing of|prices|launches|announces|closing of)\b.{0,75}\b(?:public offering|registered direct offering|private placement|at-the-market offering)\b','악재 후보','자금 조달 발표예요. 새 주식 발행 규모와 가격을 확인하세요.'),
      (r'\b(?:denied|not|seeks?|plans?|expects?|potential|pending|may|could|intends?|awaits?|submission|files?|proposed|if|application|review|non.binding|anticipated)\b','판단 보류','계획이나 조건이 포함돼 있어요. 확정 여부를 확인하세요.'),
      (r'\bannounces (?:u\.?s\.? )?fda approval of\b|\bfda approves\b|\b(?:receives?|obtains?|granted|secures?) (?:u\.?s\.? )?fda approval\b','호재 후보','미국 FDA 승인 발표예요. 승인 대상과 범위를 확인하세요.'),
      (r'\b(?:met|meets|achieved|achieves) (?:its |the |all )?primary (?:efficacy )?endpoints?\b','호재 후보','임상시험의 주요 목표를 달성했다고 발표했어요. 판매 승인 여부는 별개예요.'),
      (r'\b(?:wins|awarded|secures)\b.{0,60}\bcontract\b','호재 후보','계약 수주 발표예요. 확정 금액과 계약 기간을 확인하세요.'),
      (r'\b(?:signs|enters into) (?:a )?letter of intent\b','판단 보류','거래 의향서를 체결했어요. 최종 계약 체결 여부를 별도로 확인하세요.'),
      (r'\bdeclares (?:a )?(?:quarterly |cash )*dividend\b','판단 보류','배당 발표예요. 주당 배당금과 지급일을 확인하세요.'),
      (r'\b(?:merger|acquisition|acquire|buyout)\b','판단 보류','인수·합병 관련 소식이에요. 거래 조건과 완료 여부를 확인하세요.'),
      (r'\b(?:earnings|financial results|quarterly results|revenue)\b','판단 보류','실적 관련 소식이에요. 매출과 손익을 함께 확인하세요.'),
      (r'\b(?:clinical|trial|phase [123i]+|fda)\b','판단 보류','신약·임상 관련 발표예요. 진행 단계와 실제 결과를 확인하세요.'),
      (r'\b(?:warrants?|convertible|financing|offering|reverse stock split)\b','판단 보류','주식 수나 자금 조달에 영향을 줄 수 있는 조건을 확인하세요.')]
    for rx,tag,msg in rules:
        if re.search(rx,t,re.I):return tag,msg
    return '판단 보류','제목만으로 영향을 판단하기 어려워요. 원문을 확인하세요.'
def parse(data,name,watch,now):
    if len(data)>(16000000 if name==BW else 4000000) or b'<!DOCTYPE' in data.upper():raise ValueError()
    entries=ET.fromstring(data).findall('./channel/item')
    if not entries:
        for entry in ET.fromstring(data).findall('{*}entry')[:200]:
            try:
                item=ET.Element('item')
                link=next(c for c in entry.findall('{*}link') if c.get('rel','alternate')=='alternate')
                ET.SubElement(item,'link').text=link.get('href')
                stamp=datetime.fromisoformat(entry.findtext('{*}published') or entry.findtext('{*}updated'))
                ET.SubElement(item,'pubDate').text=stamp.strftime('%a, %d %b %Y %H:%M:%S %z')
                ET.SubElement(item,'title').text=entry.findtext('{*}title')
                ET.SubElement(item,'description').text=' '.join(' '.join(c.itertext()) for c in entry)
                entries.append(item)
            except (ValueError,TypeError,StopIteration):continue
    if not entries:raise ValueError()
    out=[]; valid=0
    for e in entries[:12000 if name==BW else 200]:
        try:
            url=e.findtext('link','').strip().split('?')[0].split('#')[0]
            u=urlsplit(url)
            if name==BW:
                if u.scheme not in ('http','https') or u.netloc!='www.businesswire.com':continue
                match=re.fullmatch(r'/news/home/([0-9]{12,20})/en(?:/[^/]*)?/?',u.path)
                if not match:continue
                if len(url)>900 or re.search(r'[\s\\]',url):continue
                url='https://www.businesswire.com'+u.path
            elif u.scheme!='https' or u.netloc!=urlsplit(FEEDS[name]).netloc or not u.path.startswith('/news-release') or len(url)>900 or re.search(r'[\s\\]',url):continue
            ts=int(parsedate_to_datetime(e.findtext('pubDate')).timestamp())
            title=clean(e.findtext('title'))[:260]
            if not title or ts>now+120:continue
            valid+=1
            if ts<now-86400:continue
            body=title+' '+clean(e.findtext('description'))[:1200]+' '+' '.join(c.text or '' for c in e if c.tag.endswith(('subject','category')))
            if name==BW:
                body=re.sub(r'\s+', ' ',body)
            tickers=sorted(set(x.rstrip('.') for x in re.findall(r'\b(?:NASDAQ(?:/?(?:CM|GS|GM)| CAPITAL MARKET)?|NYSE(?: AMERICAN|AMEX)?|AMEX|NYSEAMERICAN|NYSEAMER|OTCQ[XB]|OTC)\s*[:：]\s*([A-Z][A-Z0-9.-]{0,9})(?![\w.-])',body.upper()))&watch)
            if not tickers or len(tickers)>4 or re.search(r'class action|law (?:firm|offices)|shareholder alert|lead plaintiff|investor alert|investigat(?:es|ing) (?:claims|potential)|to present at|to participate in|announces participation in upcoming|schedules .{0,65}earnings conference call|webinar|reminds investors',title,re.I):continue
            tag,msg=classify(title)
            key=hashlib.sha256((' '.join(tickers)+re.sub(r'\W','',title.casefold())).encode()).hexdigest()[:24]
            out.append(dict(key=key,symbols=tickers,url=url,source=name,ts=ts,tag=tag,summary=msg,title=title))
        except (TypeError,ValueError,OverflowError,AttributeError):continue
    if not valid:raise ValueError('no valid links or dates')
    return valid,out
def run():
    now=int(time.time())
    if sys.argv[1]=='recheck':
        state=json.loads(Path(sys.argv[2]).read_text())
        for row in state['rows']:
            row['tag'],row['summary']=classify(row['title'])
        print(json.dumps(state));return
    raw=Path(sys.argv[1]).read_bytes()
    if hashlib.sha256(raw).hexdigest()!='fa87b6e2fc98e4f4ffe9106ae5bb2c5c7f449b56a7517f64efa0bbbfa3bb776e':raise ValueError()
    watch={s for line in raw.decode().splitlines() for s in line.split('\t')[1].split(',')}
    disabled=set(sys.argv[2:])
    collect(now,watch,disabled)

def collect(now,watch,disabled):
    def get(name,atom=False):
        try:
            with urlopen(Request(FEEDS[name].replace("RssFeed","AtomFeed") if atom else FEEDS[name],headers={'User-Agent':'MicrocapRadar/1.0 RSS Reader'}),timeout=12) as r:
                if urlsplit(r.url).netloc!=urlsplit(FEEDS[name]).netloc:raise ValueError()
                count,rows=parse(r.read(16000001 if name==BW else 4000001),name,watch,now)
            return dict(name=name,count=count,rows=rows,delay=300 if name==BW else 0,format='Atom' if atom else 'RSS')
        except Exception as e:
            code=getattr(e,'code',0)
            if code in (401,403,429,503):
                retry=e.headers.get('Retry-After','') if getattr(e,'headers',None) else ''
                delay=300 if code in (401,403,429) else 60
                try:
                    delay=max(delay,int(retry) if retry.strip().isdigit() else int(parsedate_to_datetime(retry).timestamp())-now)
                except (TypeError,ValueError,OverflowError,AttributeError):pass
                return dict(name=name,count=0,rows=[],error=str(code),delay=delay)
            if name=='GlobeNewswire' and not atom:return get(name,True)
            return dict(name=name,count=0,rows=[],error=str(getattr(e,'code',type(e).__name__)))
    with ThreadPoolExecutor(3) as pool:print(json.dumps(list(pool.map(get,[n for n in FEEDS if n not in disabled]))))
if __name__=='__main__':run()
