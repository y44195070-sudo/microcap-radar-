"""Read SEC Atom into an isolated, accession-keyed staging feed. No delivery."""
import hashlib, json, os, re, sys, time
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen
from xml.etree import ElementTree as ET
from role_audit import parse_pages

PIN='fa87b6e2fc98e4f4ffe9106ae5bb2c5c7f449b56a7517f64efa0bbbfa3bb776e'

def roster():
    raw=Path(__file__).with_name('monitor.tsv').read_bytes()
    if hashlib.sha256(raw).hexdigest()!=PIN:
        raise ValueError('roster checksum')
    out={int(k):v.split(',') for k,v in (s.split('\t') for s in raw.decode().splitlines())}
    if len(out)!=3544:
        raise ValueError('roster length')
    return out

def utc(iso):
    d=datetime.fromisoformat(iso)
    if not d.tzinfo:
        raise ValueError('timezone missing')
    return d.astimezone(timezone.utc).isoformat()

def read(raw):
    root=ET.fromstring(raw)
    if root.tag!='{http://www.w3.org/2005/Atom}feed':
        raise ValueError('unexpected feed')
    for entry in root.findall('{*}entry'):
        acc=entry.findtext('{*}id','').split('accession-number=')[-1]
        day=re.search(r'Filed:</b>\s*(\d{4}-\d\d-\d\d)',entry.findtext('{*}summary',''))
        if not re.fullmatch(r'\d{10}-\d{2}-\d{6}',acc) or not day:
            raise ValueError('invalid SEC metadata')
        yield acc,dict(form=entry.find('{*}category').attrib['term'],
                       filed=datetime.fromisoformat(day[1]).strftime('%Y%m%d'),
                       updated=utc(entry.findtext('{*}updated')))

def scan(get,old,companies,now):
    first=old is None
    if not first and (old['version']!=1 or old['roster']!=PIN or not old['anchors']):
        raise ValueError('invalid baseline')
    floor=now if first else old['started']
    anchors=set() if first else set(old['anchors'])
    pages=[]
    events={}
    conflicts={}
    overlap=False
    for start in range(0,5000,100):
        raw=get(start)
        entries=list(read(raw))
        if not entries:
            break
        pages.append(raw)
        for a,r in entries:
            existing=events.setdefault(a,r)
            if existing!=r:
                conflicts.setdefault(a,[existing])
                if r not in conflicts[a]:conflicts[a].append(r)
        if (first and len(pages)>=2) or overlap:
            break
        overlap=bool(anchors.intersection(events))
        if len(entries)<100:
            break
    if not events or (not first and not overlap):
        raise ValueError('SEC window gap or empty feed; checkpoint retained')
    clean={a:r for a,r in events.items() if a not in conflicts}
    if not clean or (not first and not anchors.intersection(clean)):
        raise ValueError('no reliable SEC overlap; checkpoint retained')
    if not first and max(x['updated'] for x in clean.values())<old['latest']:
        raise ValueError('feed moved backwards')
    evidence,errors=parse_pages(pages,events)
    rows={} if first else old['rows'].copy()
    held={} if first else old['held'].copy()
    added=0
    for a,r in events.items():
        if a in conflicts:
            held[a]=dict(r,reason=['metadata conflict'],variants=conflicts[a])
            continue
        subjects=evidence[a]
        if not any(c in companies for c,_,_ in subjects):
            continue
        if len(subjects)!=1 or errors[a]:
            held[a]=dict(r,reason=sorted(errors[a]) or ['ambiguous'])
            continue
        c,role,url=next(iter(subjects))
        if a in rows:
            if rows[a]['cik']!=c or rows[a]['form']!=r['form']:
                held[a]=dict(r,reason=['identity changed'])
            elif held.get(a,{}).get('reason')==['metadata conflict']:
                held.pop(a)
            continue
        new=not first and r['updated']>=floor
        rows[a]=dict(r,cik=c,symbols=companies[c],role=role,url=url,first_seen=now,
                     stage='pending_analysis' if new else 'baseline')
        added+=int(new)
        held.pop(a,None)
    latest=max(x['updated'] for x in clean.values())
    return dict(version=1,roster=PIN,universe=len(companies),started=floor,checked=now,
                latest=latest,anchors=list(clean)[:10],rows=rows,held=held,
                summary=dict(initial=first,pages=len(pages),scanned=len(events),added=added,
                             held=len(held),stored=len(rows),pending=sum(r['stage']=='pending_analysis' for r in rows.values())))

def fetch(offset):
    ua=os.environ['SEC_USER_AGENT'].strip()
    if not ua or not ua.isascii() or not ua.isprintable():
        raise ValueError('SEC contact required')
    url=f'https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&start={offset}&count=100&output=atom'
    time.sleep(.5)
    with urlopen(Request(url,headers={'User-Agent':ua}),timeout=40) as f:
        return f.read(2_000_000)

if __name__=='__main__':
    path=Path(sys.argv[1])
    old=json.loads(path.read_bytes()) if path.exists() else None
    result=scan(fetch,old,roster(),datetime.now(timezone.utc).isoformat())
    tmp=path.with_suffix('.tmp')
    tmp.write_text(json.dumps(result,sort_keys=True,indent=1)+'\n')
    tmp.replace(path)
    print(json.dumps(result['summary']))
