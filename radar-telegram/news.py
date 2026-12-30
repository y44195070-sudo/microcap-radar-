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
def assess(title):
    t=title.casefold().replace('‑','-').replace('–','-')
    def has(rx):return re.search(rx,t) is not None
    tag,msg=classify(title)
    def result(level,topic,direction=tag,summary=msg):
        return dict(priority=level,topic=topic,tag=direction,summary=summary)
    if has(r'\b(?:delisting (?:notice|determination)|notice of delisting|transition .{0,35}to otc)\b'):
        return result('주요','상장 유지','악재 후보','상장폐지 통지나 장외시장 이전 소식이에요. 이의 신청 여부와 거래 가능 날짜를 확인하세요.')
    if has(r'non[- ]compliance notice|minimum bid price deficiency'):
        return result('주요','상장 요건','악재 후보','상장 기준을 충족하지 못했다는 통지예요. 시정 기한과 회사의 대응을 확인하세요.')
    if has(r'\breverse (?:stock|share) split\b'):
        return result('주요','주식 병합','판단 보류','여러 주를 한 주로 합치는 주식 병합 관련 소식이에요. 확정 여부와 비율, 적용일을 확인하세요.')
    if has(r'\b(?:nasdaq|nyse) halts\b|trading (?:halted|suspended)|late filing of|failure to timely file'):
        return result('주요','거래·공시')
    if has(r'participation in .{0,65}private placement'):
        return result('일반','투자 참여','판단 보류','사모 발행에 참여한다는 소식이에요. 어느 회사가 주식을 발행하는지 확인하세요.')
    if has(r'\b(?:public offering|registered direct offering|private placement|at.the.market offering|convertible (?:notes?|debt|bonds?))\b'):
        if has(r'\b(?:withdraw\w*|cancel\w*|terminat\w*|proposed|considering|plans?|intends?|potential|suspension|resale|selling stockholders?|secondary|refinances?)\b'):
            return result('주요','조달 조건','판단 보류','자금 조달이나 매각 조건에 관한 발표예요. 실제로 새 주식을 발행하는지 확인하세요.')
        if has(r'convertible'):
            return result('주요','전환 증권','판단 보류','주식으로 바꿀 수 있는 증권 관련 소식이에요. 전환 가격과 늘어날 수 있는 주식 수를 확인하세요.')
        return result('주요','자금 조달')
    if has(r'\b(?:failed to meet|fails? to meet|did not meet|misses?)\b.{0,55}(?:endpoint|clinical goal)|clinical hold imposed|primary (?:efficacy )?endpoint (?:was )?not met'):
        return result('주요','임상 차질','악재 후보','임상 목표 미달이나 시험 중단 관련 발표예요. 대상 시험과 사유를 확인하세요.')
    if has(r'\bfda\b') and has(r'complete response letter|rejects?|denies|denied|refusal to file'):
        return result('주요','FDA 심사 차질','판단 보류','FDA 심사에 차질이 있다는 발표예요. 보완 요청 내용과 재신청 가능성을 확인하세요.')
    if has(r'\bfda\b') and has(r'\b(?:submits?|submitted|future|possible|expected|seeks?|seeking|applies|awaits?|pending|plans?|expects?|if|may|could|not|anticipated|target date|under review)\b|accepts .{0,40}for review'):
        return result('일반','FDA 절차','판단 보류','FDA 신청이나 심사 관련 소식이에요. 이 제목만으로는 최종 승인을 확인할 수 없어요.')
    if tag=='호재 후보' and 'FDA 승인 발표' in msg:
        if has(r'\b(?:ind|investigational|clinical trial|to initiate|to begin|to proceed|to conduct|to start|phase [123i]+)\b'):
            return result('일반','임상 절차','판단 보류','임상시험 진행 관련 소식이에요. 제품 판매 승인과 구분하세요.')
        return result('주요','FDA 승인')
    if tag=='호재 후보' and '임상시험' in msg:return result('주요','임상 결과')
    if has(r'non.binding|letter of intent|memorandum of understanding|\bmou\b'):
        return result('일반','협의 단계','판단 보류','거래를 논의하는 단계예요. 최종 계약과 확정 금액을 별도로 확인하세요.')
    if has(r'\b(?:wins?|awarded|secures?|receives?|signs?|renewal of)\b.{0,85}\b(?:contracts?|purchase orders?|orders?)\b'):
        if has(r'\b(?:up to|potential|terminated|termination|cancels?|cancelled|canceled|lost|loses|fails?|failed|denied|seeking|subject to|may|could|plans?|if|conditional|expects?|not|seeks?|framework|ceiling|maximum)\b'):
            return result('일반','조건부 계약','판단 보류','제목에 조건이 붙어 있어요. 계약 한도와 실제 확정 주문액을 구분하세요.')
        return result('주요' if has(r'\$\s*\d') else '일반','계약·수주','호재 후보','계약이나 주문 관련 발표예요. 실제 주문액과 납품 기간을 확인하세요.')
    if has(r'opportunity to lead|sued for securities law violations'):
        return result('참고','소송 안내','판단 보류','증권 소송 관련 안내예요. 소송 제기와 법원의 판결은 구분하세요.')
    if has(r'\b(?:participation (?:in|at)|to participate at|to showcase|to exhibit|corporate presentation|weekly scorecard|to host|timing of|to report|conference call details|wins? .{0,50}award)\b'):
        return result('참고','일정·홍보 등','판단 보류','행사나 일정 등 안내성 제목으로 분류했어요. 구체적인 발표 내용은 원문에서 확인하세요.')
    return result('일반','기업 소식')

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
            key=hashlib.sha256((' '.join(tickers)+re.sub(r'\W','',title.casefold())).encode()).hexdigest()[:24]
            out.append(dict(key=key,symbols=tickers,url=url,source=name,ts=ts,title=title,**assess(title)))
        except (TypeError,ValueError,OverflowError,AttributeError):continue
    if not valid:raise ValueError('no valid links or dates')
    return valid,out
def run():
    now=int(time.time())
    if sys.argv[1]=='recheck':
        state=json.loads(Path(sys.argv[2]).read_text())
        for row in state['rows']:
            row.update(assess(row['title']))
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
