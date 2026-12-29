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

def plain89(body):
    p=Plain()
    p.feed(body)
    return ' '.join(''.join(p.parts).split())

def references(raw,cik,current):
    hits={}
    for body in re.findall(r'<DOCUMENT>(.*?)</DOCUMENT>',raw,re.S|re.I):
        if not re.search(r'<FILENAME>\s*[\w.-]+\.html?\s*<',body,re.I): continue
        for m in re.finditer(r'''href\s*=\s*["'](?:(?:https?:)?//(?:www\.)?sec\.gov)?/Archives/edgar/data/0*(\d+)/(\d{18})/([\w.-]+)(?:#[^"']*)?["']''',body,re.I):
            c,a,f=m.groups()
            if int(c)!=cik or a==current.replace('-',''): continue
            snippet=plain89(body[max(0,m.start()-800):m.end()+1000])
            if not re.search(r'\bwarrants?\b',snippet,re.I): continue
            acc=a[:10]+'-'+a[10:12]+'-'+a[12:]
            hits.setdefault(acc,{})[f]=snippet[:550]
    return sorted(hits.items(),key=lambda x:not any(re.search(r'ex(?:hibit)?[-_0]*(?:4|10)',f,re.I) for f in x[1]))[:3]

def clauses90(text):
    buckets=[[],[],[],[]]
    for s in re.split(r'(?<=[.!?])\s+',text):
        if not 12<=len(s)<=1800: continue
        for g,rx in zip(buckets,[
            r'\b(?:exercise|warrant) price.{0,80}\$\s*\d',
            r'\b(?:floor price|minimum exercise price|minimum warrant price|not (?:be )?(?:less|lower) than|in no event.{0,80}below)',
            r'\b(?:exercise|warrant) price.{0,100}(?:reset|reduced|adjusted to|vwap|ratchet|market value)|(?:ratchet|reset|dilutive issuance).{0,160}(?:exercise|warrant) price',
            r'\bwarrants?\b.{0,500}\b(?:purchase|price of|at a price|paying|exercise at).{0,180}\$\s*\d']):
            if len(g)<4 and re.search(rx,s,re.I) and s not in g: g.append(s)
    for m in re.finditer(r'the term .?warrant price.{0,300}prior sentence',text,re.I):
        prev=re.split(r'(?<=[.!?])\s+',text[:m.start()].strip())[-1]
        if '$' in prev and len(prev)<=1800: buckets[0].insert(0,prev)
    return list(dict.fromkeys(q for g in buckets for q in g))

def prior(raw,acc,files,cutoff):
    date=re.search(r'FILED AS OF DATE:\s*(\d{8})',raw[:12000])
    if not date or date[1]>=cutoff: return []
    docs,_=extract(raw,'_')
    out=[]
    for body in re.findall(r'<DOCUMENT>(.*?)</DOCUMENT>',raw,re.S|re.I):
        name=re.search(r'<FILENAME>\s*([\w.-]+\.(?:html?|txt))\s*<',body,re.I)
        if not name or not re.search(r'<TYPE>\s*EX-(4|10)(?:[.-]\d+)*\s*<',body,re.I): continue
        f=name[1]
        s=plain89(re.split('<TEXT>',body,1,flags=re.I)[-1])
        title=s[:400]
        if not re.search(r'\bwarrant(?:s? agreement| to purchase| amendment|s?\b)',title,re.I): continue
        change=bool(re.search(r'\bamendment\b|amended and restated|waiver|modification',title[:200],re.I))
        if not change and not re.search(r'\b(?:this warrant\b|warrant agreement|purchase warrant|warrant to purchase)',s[:1800],re.I): continue
        if re.search(r'purchase agreement|registration rights agreement|employment agreement',title[:130],re.I) and not re.search('warrant agreement',title[:130],re.I): continue
        direct=f in files
        out.append(dict(acc=acc,file=f,date=date[1],direct=direct,change=change,title=title,clauses=clauses90(s),
                        context=files.get(f,next(iter(files.values()))),
                        quotes=next((d['quotes'][:5] for d in docs if d['file']==f),[])))
    return sorted(out,key=lambda x:not x['direct'])[:4]

def download(client,ua,cik,acc):
    time.sleep(.55)
    url=f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace('-','')}/{acc}.txt"
    req=urllib.request.Request(url,headers={'User-Agent':ua,'Accept-Encoding':'gzip'})
    with client.open(req,timeout=12) as res:
        stream=gzip.GzipFile(fileobj=res) if res.headers.get('Content-Encoding')=='gzip' else res
        b=stream.read(64000001)
    if len(b)>64000000 or b'</SEC-DOCUMENT>' not in b or acc.encode() not in b[:5000]: return ''
    return b.decode('utf-8','replace')

def main(feed,path):
    ua=os.environ['SEC_USER_AGENT'].strip()
    if '@' not in ua: raise SystemExit('SEC contact missing')
    rows={k:r for k,r in json.loads(Path(feed).read_text())['rows'].items() if re.fullmatch(r'\d{10}-\d{2}-\d{6}',k) and any('warrant' in str(v).lower() for _,v in (r.get('analysis') or {}).get('facts',[]))}
    cached=json.loads(path.read_text())['rows'] if path.exists() else {}
    import copy
    done={k:copy.deepcopy(v) for k,v in cached.items() if k in rows}
    keys=sorted({k for k in rows if 'prior' not in done.get(k,{}) or done[k].get('retry') or any('clauses' not in d for d in done[k]['prior'])},key=lambda k:(bool(done.get(k,{}).get('prior')),bool(done.get(k,{}).get('activity')),rows[k]['form'].startswith(('8-K','6-K','424','S-','F-')),rows[k]['filed']),reverse=True)
    client=urllib.request.build_opener(Direct())
    count=0
    for k in keys[:75]:
        existing=done.get(k,{}).get('prior',[])
        if not any('clauses' not in d for d in existing): continue
        try:
            for acc in {d['acc'] for d in existing if 'clauses' not in d}:
                if not re.fullmatch(r'\d{10}-\d{2}-\d{6}',acc): continue
                old=download(client,ua,int(rows[k]['cik']),acc)
                for body in re.findall(r'<DOCUMENT>(.*?)</DOCUMENT>',old,re.S|re.I):
                    file=re.search(r'<FILENAME>\s*([\w.-]+)\s*<',body,re.I)
                    for d in existing:
                        if file and d['acc']==acc and d['file']==file[1]:
                            d['clauses']=clauses90(plain89(re.split('<TEXT>',body,1,flags=re.I)[-1]))
                            count+=1
        except urllib.error.HTTPError as err:
            if err.code in (403,429): raise
        except (ValueError,OSError,EOFError): pass
    for k in keys[:75]:
        if k in done and done[k].get('prior') and not done[k].get('retry'): continue
        r=rows[k]
        cik=int(r['cik'])
        try:
            raw=download(client,ua,cik,k)
            if not raw:
                print(k,'incomplete or oversized submission')
                continue
            docs,activity=extract(raw,r['form'])
            item=dict(cik=cik,docs=docs,activity=activity,prior=[],retry=True)
            # Keep verified current documents even when older exhibits cannot be fetched.
            if k not in done:
                done[k]=item
                count+=1
            for acc,files in references(raw,cik,k):
                old=download(client,ua,cik,acc)
                if not old: raise ValueError('Incomplete referenced filing')
                item['prior'].extend(prior(old,acc,files,r['filed']))
            item['retry']=False
            if done[k] is not item: count+=1
            done[k]=item
        except urllib.error.HTTPError as e:
            print(k,e.code)
            if e.code in (403,429): break
        except (OSError,EOFError,ValueError) as e: print(k,type(e).__name__)
    if keys and not count: raise SystemExit('No submissions retrieved')
    if done!=cached or not path.exists():
        path.write_text(json.dumps(dict(updated=datetime.now(timezone.utc).isoformat(),rows=done),ensure_ascii=False))
    print('checked',len(done),'with evidence',sum(bool(v['docs']) for v in done.values()))
if __name__=='__main__': main(sys.argv[1],Path(sys.argv[2]))
