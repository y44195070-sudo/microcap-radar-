import re, os, sys, json, time, gzip, urllib.request, urllib.error
from html.parser import HTMLParser
from pathlib import Path
from datetime import datetime, timezone

class Plain(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts=[]
        self.hide=0
    def handle_starttag(self,t,a):
        if t in ('style','script','ix:hidden','ix:header'): self.hide+=1
        if t in ('br','p','div','td','tr','li'): self.parts.append(' ')
    def handle_endtag(self,t):
        if t in ('style','script','ix:hidden','ix:header'): self.hide=max(0,self.hide-1)
    def handle_data(self,s):
        if not self.hide: self.parts.append(s)
eloc=re.compile(r'\b(?:ELOC|SEPA|equity line(?: of credit)?|equity purchase facility|standby equity (?:purchase|distribution)|equity line purchase|ELOC Shares)\b',re.I)
def extract(raw,form):
    docs=[]
    for chunk in re.findall(r'<DOCUMENT>(.*?)</DOCUMENT>',raw,re.S|re.I):
        typ=re.search(r'<TYPE>\s*([^\s<]+)',chunk,re.I)
        name=re.search(r'<FILENAME>\s*([\w.-]+\.(?:html?|txt))\s*(?:<|$)',chunk,re.I)
        if not typ or not name: continue
        t=typ[1].upper()
        if t!=form and not re.fullmatch(r'EX-(1|10|99)(?:[.\-]\d+)*',t): continue
        body=re.split('<TEXT>',chunk,1,flags=re.I)[-1]
        p=Plain()
        p.feed(body)
        s=' '.join(''.join(p.parts).split()).replace('‐','-').replace('‑','-')
        if not eloc.search(s): continue
        lines=[]
        for line in re.split(r'(?<=[.!?])\s+(?=[A-Z0-9(])',s):
            if not 15<len(line)<=1400: continue
            if re.search(r'prohibition on|prohibited from',line,re.I):continue
            if not (eloc.search(line) or re.search(r'\b(?:VWAP|volume.weighted|purchase price|advance notice|purchase notice|commitment amount|available amount|remaining commitment|purchase agreement|White Lion|Yorkville)\b',line,re.I)):continue
            if not re.search(r'\$|%|discount|remaining|terminat|available|issued|entered into',line,re.I):continue
            if line not in lines:lines.append(line)
        lines.sort(key=lambda l:(not bool(re.search(r'\b(?:discount|remaining|available|terminated|VWAP)\b',l,re.I)),not bool(eloc.search(l))))
        if lines:docs.append(dict(file=name[1],quotes=lines[:45]))
    return docs[:6]

class Direct(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args): return None

def main(feed,path):
    ua=os.environ['SEC_USER_AGENT'].strip()
    if '@' not in ua: raise SystemExit('SEC contact missing')
    rows={k:r for k,r in json.loads(Path(feed).read_text())['rows'].items() if re.fullmatch(r'\d{10}-\d{2}-\d{6}',k) and any((eloc.search(str(v)) or 'ELOC' in str(_)) for _,v in (r.get('analysis') or {}).get('facts',[]))}
    cached=json.loads(path.read_text())['rows'] if path.exists() else {}
    done={k:v for k,v in cached.items() if k in rows}
    keys=sorted(rows.keys()-done.keys(),key=lambda k:(rows[k]['form'].startswith(('8-K','6-K','424','S-','F-')),rows[k]['filed']),reverse=True)
    client=urllib.request.build_opener(Direct())
    count=0
    for k in keys[:30]:
        r=rows[k]
        url=f"https://www.sec.gov/Archives/edgar/data/{int(r['cik'])}/{k.replace('-','')}/{k}.txt"
        time.sleep(.5)
        try:
            req=urllib.request.Request(url,headers={'User-Agent':ua,'Accept-Encoding':'gzip'})
            with client.open(req,timeout=18) as res:
                stream=gzip.GzipFile(fileobj=res) if res.headers.get('Content-Encoding')=='gzip' else res
                b=stream.read(64000001)
            if len(b)>64000000 or b'</SEC-DOCUMENT>' not in b or k.encode() not in b[:5000]:
                print(k,'incomplete or oversized submission')
                continue
            docs=extract(b.decode('utf-8','replace'),r['form'])
            done[k]=dict(cik=int(r['cik']),docs=docs)
            count+=1
        except urllib.error.HTTPError as e:
            print(k,e.code)
            if e.code in (403,429): break
        except (OSError,EOFError,ValueError) as e: print(k,type(e).__name__)
    if keys and not count: raise SystemExit('No submissions retrieved')
    if done!=cached or not path.exists():
        path.write_text(json.dumps(dict(updated=datetime.now(timezone.utc).isoformat(),rows=done),ensure_ascii=False))
    print('checked',len(done),'with evidence',sum(bool(v['docs']) for v in done.values()))
if __name__=='__main__': main(sys.argv[1],Path(sys.argv[2]))
