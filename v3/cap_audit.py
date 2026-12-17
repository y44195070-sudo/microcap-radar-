"""Reconcile a complete Stock Analysis US stock listing against the SEC universe.
python cap_audit.py sec world idx pages stocks > expanded.json
Read-only staging. Market cap figures are estimates without guaranteed price dates.
"""
import hashlib
import json
import re
import sys
import unicodedata
from pathlib import Path
from collections import defaultdict, Counter
from universe import build, tier
from role_audit import audit

def listing(folder):
    rows = {}
    hashes = {}
    total = None
    page = 1
    while total is None or len(rows) < total:
        raw = (folder / str(page)).read_bytes()
        hashes[str(page)] = hashlib.sha256(raw).hexdigest()
        text = raw.decode('utf8')
        if f'index:"stocks",main:"s",count:500,page:{page},' not in text:
            raise ValueError('Wrong listing page')
        block = text.split('data:{columns:["s","n","industry","marketCap"],rows:',1)[1]
        entries, end = json.JSONDecoder().raw_decode(block)
        count = int(re.match(r'},resultsCount:(\d+),',block[end:])[1])
        if total is None:
            total = count
        if count != total or count <= 0 or len(entries)!=min(500,total-len(rows)):
            raise ValueError('Incomplete or inconsistent listing')
        for entry in entries:
            symbol,name,industry,cap=entry+[None] if len(entry)==3 else entry
            if not symbol or symbol in rows or not name:
                raise ValueError('Duplicate or missing identity')
            rows[symbol] = (name,industry,cap)
        page += 1
    return rows,hashes

def canonical(name):
    name = unicodedata.normalize('NFKD',name.casefold()).encode('ascii','ignore').decode()
    name = re.sub(r'\s*/[a-z ]{2,12}/\s*$','',name)
    name = re.sub(r'\s*\((singapore|cayman islands)\)$','',name)
    name = name.replace('public ltd co','plc').replace('+',' plus ')
    name = re.sub(r'\b(corporation|company|incorporation)\b',lambda m:{'corporation':'corp','company':'co','incorporation':'inc'}[m[1]],name)
    parts = re.findall('[a-z0-9]+',name.replace('&',' and ').replace("'",'').replace('.',''))
    if parts[:1]==['the']:
        parts.pop(0)
    while len(parts)>1 and parts[-1] in {'inc','incorporated','corp','corporation','limited','ltd','co','company','plc','llc','sa','nv','ag','lp'}:
        parts.pop()
    return ''.join(parts)

def reconcile(data,rows):
    owners=defaultdict(set)
    for cik,c in data['companies'].items():
        for s in c['symbols']:
            owners[s.replace('-','.')].add(cik)
    reasons=Counter()
    transitions=Counter()
    for cik,c in data['companies'].items():
        old=c['tier']
        caps=set()
        evidence=[]
        reason='no_symbol'
        for s in c['symbols']:
            s=s.replace('-','.')
            if s not in rows:
                continue
            name,industry,cap=rows[s]
            if len(owners[s])!=1 or not canonical(name) or canonical(name)!=canonical(c['name']):
                reason='identity_review'
                continue
            if type(cap) not in (int,float) or not 0<cap<1e16:
                reason='invalid_cap'
                continue
            caps.add(cap)
            evidence.append((s,name,industry,cap))
        if caps:
            c['listing_evidence']=evidence
            c['cap_range']=[min(caps),max(caps)]
            if len({tier(x,data['limit_usd']) for x in caps})>1:
                reason='multiple_caps'
                c['tier']='unknown'
            else:
                cap=min(caps)
                current=tier(cap,data['limit_usd'])
                if old!='unknown' and current!=old:
                    c['tier']='unknown'
                    reason='threshold_conflict'
                elif old=='unknown':
                    c.update(estimate_usd=cap if len(caps)==1 else None,tier=current)
            if c['tier']=='unknown':
                c['prior_estimate_usd']=c['estimate_usd']
                c['estimate_usd']=None
        if c['tier']=='unknown':
            c['hold']=reason
            reasons[reason]+=1
        transitions[old+'->'+c['tier']]+=1
    events=data['events']
    for e in events.values():
        e['links']={k:data['companies'][k]['tier'] for k in e['links']}
    data['stats'].update(issuer_tiers=Counter(c['tier'] for c in data['companies'].values()),
        transitions=transitions,holds=reasons,
        candidate_links=sum('candidate' in e['links'].values() for e in events.values()),
        candidate_role_check=sum('candidate' in e['links'].values() and e['role_check'] for e in events.values()))

def backfill(data,result,archive):
    # Drafts outside the rolling feed require a separate archived filing index.
    for acc,row in result['rows'].items():
        if row['status']!='missing' or row['form']!='DRS':
            continue
        path=archive/(acc+'-index.htm')
        if not path.is_file():
            continue
        raw=path.read_bytes()
        html=raw.decode('latin1')
        if f'<title>EDGAR Filing Documents for {acc}</title>' not in html or '<strong>Form DRS</strong>' not in html:
            continue
        blocks=re.findall(r'<span class="companyName">(.*?)</span>',html,re.S)
        dates=re.findall(r'Filing Date</div>\s*<div class="info">([0-9-]+)</div>',html)
        if len(blocks)!=1 or '(Filer)' not in blocks[0] or len(dates)!=1 or dates[0].replace('-','')!=row['filed']:
            continue
        ids=re.findall(r'CIK=(\d+)&amp;action=getcompany',blocks[0])
        if len(ids)!=1:
            continue
        c=int(ids[0])
        prefix=f"/Archives/edgar/data/{c}/{acc.replace('-','')}/"
        if data['events'][acc]['links'].get(c)!='candidate' or prefix+acc+'.txt' not in html:
            continue
        row.update(status='verified',role='Filer',cik=c,tier='candidate',symbols=data['companies'][c]['symbols'],
                   url='https://www.sec.gov'+prefix+path.name,archive_digest=hashlib.sha256(raw).hexdigest())
    result['counts']=Counter(v['status'] for v in result['rows'].values())
    result['unresolved']=sum(v['status'] not in ('verified','excluded') for v in result['rows'].values())

def run(sec,world,idx,pages,stocks,archive=None):
    data=build(sec,world,idx)
    rows,hashes=listing(stocks)
    reconcile(data,rows)
    raw=[p.read_bytes() for p in sorted(pages.iterdir()) if p.name.isdigit()]
    if not raw:
        raise ValueError('No role evidence')
    result=audit(data,idx.read_bytes(),raw)
    if archive:
        backfill(data,result,archive)
    result['stats']=data['stats']
    result['companies']=data['companies']
    result['listing_hashes']=hashes
    result['page_hashes']=sorted(hashlib.sha256(x).hexdigest() for x in raw)
    result['limit_usd']=data['limit_usd']
    result['cap_asof']=None
    result['listing_size']=len(rows)
    result['target_count']=len({r['cik'] for r in result['rows'].values() if r['status']=='verified'})
    return result

if __name__=='__main__':
    print(json.dumps(run(*map(Path,sys.argv[1:])),sort_keys=True))
