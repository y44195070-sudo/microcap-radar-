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

def extract(raw,form):
    docs=[]
    activity=[]
    for chunk in re.findall(r'<DOCUMENT>(.*?)</DOCUMENT>',raw,re.S|re.I):
        typ=re.search(r'<TYPE>\s*([^\s<]+)',chunk,re.I)
        name=re.search(r'<FILENAME>\s*([\w.-]+\.(?:html?|txt))\s*(?:<|$)',chunk,re.I)
        if not typ or not name: continue
        t=typ[1].upper()
        if t!=form and not re.fullmatch(r'EX-(4|10|99)(?:[.\-]\d+)*',t): continue
        body=re.split('<TEXT>',chunk,1,flags=re.I)[-1]
        if not re.search('warrant',body,re.I): continue
        p=Plain()
        p.feed(body)
        s=' '.join(''.join(p.parts).split())
        contract=t.startswith('EX-') and bool(re.search(r'\b(?:common stock purchase warrant|warrant to purchase (?:shares|common stock)|pre-funded (?:common stock purchase )?warrant)\b',s[:650],re.I)) and bool(re.search(r'this warrant\b',s,re.I))
        groups={}
        moves={}
        for sentence in re.split(r'(?<=[.!?])\s+',s):
            if not 12<len(sentence)<=850: continue
            if not contract and not re.search(r'\bwarrants?\b',sentence,re.I): continue
            if re.search(r'\bwarrants\b',sentence,re.I) and re.search(r'\d|\bno\b',sentence,re.I):
                for tag,pattern in [('balance',r'outstanding|remain(?:ed|ing)?|unexercised'),('used',r'exercised|exercise of'),('removed',r'cancel[el]ed|canceled|expired|forfeited|terminated'),('issued',r'issued|issuance of|sold')]:
                    if re.search(pattern,sentence,re.I):
                        bucket=moves.setdefault(tag,[])
                        if len(bucket)<6 and sentence not in bucket: bucket.append(sentence)
            for key,rx in [('cash',r'cashless|only for cash|for cash only'),('reset',r'exercise price.*(?:reset|ratchet|vwap|re-?pric)|(?:reset|ratchet|vwap|re-?pric).*exercise price'),('price',r'exercise price.{0,60}\$\s*\d'),('terms',r'fixed exercise price|exercise price.*subject to adjustment')]:
                if re.search(rx,sentence,re.I):
                    g=groups.setdefault(key,[])
                    if len(g)<3 and sentence not in g: g.append(sentence)
        if moves:
            activity.append(dict(file=name[1],kind=t,lines=list(dict.fromkeys(line for group in moves.values() for line in group))))
        quotes=list(dict.fromkeys(q for g in groups.values() for q in g))
        if quotes: docs.append(dict(file=name[1],kind=t,contract=contract,quotes=quotes))
    return sorted(docs,key=lambda d:not d['contract'])[:10],activity[:12]

class Direct(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args): return None

def main(feed,path):
    ua=os.environ['SEC_USER_AGENT'].strip()
    if '@' not in ua: raise SystemExit('SEC contact missing')
    rows={k:r for k,r in json.loads(Path(feed).read_text())['rows'].items() if re.fullmatch(r'\d{10}-\d{2}-\d{6}',k) and any('warrant' in str(v).lower() for _,v in (r.get('analysis') or {}).get('facts',[]))}
    cached=json.loads(path.read_text())['rows'] if path.exists() else {}
    done={k:v for k,v in cached.items() if k in rows}
    keys=sorted({k for k in rows if 'activity' not in done.get(k,{})},key=lambda k:(rows[k]['form'].startswith(('8-K','6-K','424','S-','F-')),rows[k]['filed']),reverse=True)
    client=urllib.request.build_opener(Direct())
    count=0
    for k in keys[:45]:
        r=rows[k]
        url=f"https://www.sec.gov/Archives/edgar/data/{int(r['cik'])}/{k.replace('-','')}/{k}.txt"
        time.sleep(.5)
        try:
            req=urllib.request.Request(url,headers={'User-Agent':ua,'Accept-Encoding':'gzip'})
            with client.open(req,timeout=18) as res:
                stream=gzip.GzipFile(fileobj=res) if res.headers.get('Content-Encoding')=='gzip' else res
                b=stream.read(20000001)
            if len(b)>20000000 or b'</SEC-DOCUMENT>' not in b or k.encode() not in b[:5000]: continue
            docs,activity=extract(b.decode('utf-8','replace'),r['form'])
            done[k]=dict(cik=int(r['cik']),docs=docs,activity=activity)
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
