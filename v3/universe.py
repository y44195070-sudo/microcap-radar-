"""Offline SEC daily index join. Usage: python universe.py sec world idx > candidates.json
Inputs: www.sec.gov/files/company_tickers_exchange.json,
companiesmarketcap.com/?download=csv (USD estimates, undated),
www.sec.gov/Archives/edgar/daily-index/YYYY/QTRn/master.YYYYMMDD.idx
Do not infer issuer status from reporting-party records. No notifications.
"""
import csv, json, re, sys, hashlib
from collections import defaultdict, Counter
from pathlib import Path
from datetime import datetime

def words(name):
    return set(re.findall('[a-z0-9]+',name.lower()))-set('the of and group co inc corporation limited ltd holdings holding corp plc international company technologies technology sa ag nv financial services capital bank'.split())

def tier(cap,limit):
    if not cap or cap<=0: return 'unknown'
    return 'candidate' if cap<=limit else 'above'

def build(sec,world,idx,limit=2_000_000_000):
    names,aliases,owners={},defaultdict(set),defaultdict(set)
    for cik,name,ticker,exchange in json.loads(sec.read_bytes())['data']:
        if exchange not in {'NYSE','Nasdaq','CBOE','TXSE'}: continue
        names[cik]=name
        aliases[cik].add(ticker)
        owners[ticker].add(cik)
    caps=defaultdict(set)
    with world.open(encoding='utf-8-sig',newline='') as f:
        for row in csv.DictReader(f):
            symbol=row['Symbol']
            if len(owners.get(symbol,()))!=1: continue
            cik=next(iter(owners[symbol]))
            if not words(names[cik]) & words(row['Name']): continue
            val=row['marketcap']
            if val.isdigit() and int(val)>0: caps[cik].add(int(val))
    if not names or not caps: raise ValueError('Empty universe or no cap matches')
    companies={}
    for c in sorted(names):
        cap=next(iter(caps[c])) if len(caps[c])==1 else None
        companies[c]=dict(name=names[c],symbols=sorted(aliases[c]),estimate_usd=cap,tier=tier(cap,limit))
    events={}
    rows=0
    for line in idx.read_bytes().decode('latin1').splitlines():
        if not line[:1].isdigit(): continue
        cik,_,form,day,path=line.split('|')
        datetime.strptime(day,'%Y%m%d')
        m=re.fullmatch(r'edgar/data/(\d+)/(\d{10}-\d{2}-\d{6})\.txt',path)
        if not m or int(m[1])!=int(cik): raise ValueError(line)
        rows+=1
        acc=m[2]
        ev=events.setdefault(acc,dict(form=form,filed=day,links={}))
        if (ev['form'],ev['filed'])!=(form,day): raise ValueError(acc)
        if int(cik) in companies:
            ev['links'][int(cik)]=companies[int(cik)]['tier']
    if not events: raise ValueError('Empty SEC index')
    for acc,e in events.items():
        e['url']='https://www.sec.gov/edgar/search/#/q='+acc
        e['role_check']=e['form'].split('/')[0] in {'3','4','5','144','SCHEDULE 13G','SCHEDULE 13D','SC 13G','SC 13D'} or len(e['links'])>1
    stats=dict(raw_rows=rows,unique_accessions=len(events),issuers=len(names),
               issuer_tiers=Counter(c['tier'] for c in companies.values()),
               linked=sum(bool(e['links']) for e in events.values()),
               candidate_links=sum('candidate' in e['links'].values() for e in events.values()),
               candidate_role_check=sum('candidate' in e['links'].values() and e['role_check'] for e in events.values()))
    return dict(limit_usd=limit,cap_asof=None,stats=stats,companies=companies,events=events,
        hashes={key:hashlib.sha256(p.read_bytes()).hexdigest() for key,p in zip(['sec','caps','index'],[sec,world,idx])})

def resolve(data,xml):
    """Enrich only matching index records. Missing entries remain unresolved."""
    import xml.etree.ElementTree as ET
    subjects=defaultdict(set)
    for entry in ET.fromstring(xml).findall('{*}entry'):
        title=entry.findtext('{*}title','')
        match=re.search(r'\((\d+)\) \((Issuer|Subject)\)$',title)
        acc=entry.findtext('{*}id','').split('accession-number=')[-1]
        if match and acc in data['events']:
            subjects[acc].add(int(match[1]))
    for acc,ids in subjects.items():
        e=data['events'][acc]
        if len(ids)==1 and e['role_check']:
            c=next(iter(ids))
            e.update(subject=c,subject_tier=e['links'].get(c,'unmatched'),role_check=False)
    data['stats']['remaining_role_checks']=sum('candidate' in e['links'].values() and e['role_check'] for e in data['events'].values())

if __name__=='__main__':
    data=build(*map(Path,sys.argv[1:4]))
    if len(sys.argv)>4:
        xml=Path(sys.argv[4]).read_bytes()
        resolve(data,xml)
        data['hashes']['atom']=hashlib.sha256(xml).hexdigest()
    print(json.dumps(data,ensure_ascii=False))
