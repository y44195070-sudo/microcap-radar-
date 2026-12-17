"""Resolve candidate role checks from raw daily index and SEC Atom pages.
Usage: python role_audit.py sec world idx pages > audit.json
Page filenames are integer offsets. Never sends alerts or changes the live feed.
"""
import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from xml.etree import ElementTree as ET
from universe import build

def parse_pages(pages, events):
    evidence = defaultdict(set)
    errors = defaultdict(set)
    for raw in pages:
        root = ET.fromstring(raw)
        if root.tag.split('}')[-1] != 'feed':
            raise ValueError('Missing Atom feed')
        for node in root.findall('{*}entry'):
            acc = node.findtext('{*}id', '').split('accession-number=')[-1]
            if acc not in events:
                continue
            event = events[acc]
            form = event['form']
            title = node.findtext('{*}title', '')
            match = re.search(r'\((\d+)\) \((Issuer|Subject|Filer)\)$', title)
            if not match:
                continue
            cik = int(match[1])
            role = match[2]
            base = form.split('/')[0]
            if base in {'3','4','5'}:
                wanted = 'Issuer'
            elif base in {'144','SCHEDULE 13G','SCHEDULE 13D','SC 13G','SC 13D','425','F-6 POS','DFAN14A','SC TO-I'}:
                wanted = 'Subject'
            elif base in {'8-K','6-K','S-1','F-1','S-3','F-3','424B3','424B5','S-8','S-4','EFFECT','DEF 14A','DEFA14A','PRE 14A','D','40-17G','497AD','10-Q','10-K','20-F','NPORT-P','RW','ARS','PREM14A','NT 10-Q','424B4'}:
                wanted = 'Filer'
            else:
                wanted = None
            category = node.find('{*}category')
            link = node.find('{*}link')
            date = re.search(r'Filed:</b>\s*(\d{4}-\d{2}-\d{2})', node.findtext('{*}summary', ''))
            url = f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace('-', '')}/{acc}-index.htm"
            if category is None or category.get('term') != form or not title.startswith(form+' - '):
                errors[acc].add('form')
            if wanted != role:
                errors[acc].add('role')
            if not date or date[1].replace('-', '') != event['filed']:
                errors[acc].add('date')
            if link is None or link.get('href') != url:
                errors[acc].add('link')
            evidence[acc].add((cik,role,url))
    return evidence,errors

def audit(data, index, pages):
    if hashlib.sha256(index).hexdigest()!=data['hashes']['index']:
        raise ValueError('Index hash mismatch')
    members = defaultdict(set)
    for row in index.decode('latin1').splitlines():
        if row[:1].isdigit():
            cik,_,_,_,path = row.split('|')
            members[Path(path).stem].add(int(cik))
    events = {a:e for a,e in data['events'].items() if 'candidate' in e['links'].values()}
    if len(events)!=data['stats']['candidate_links'] or any('subject' in e for e in events.values()):
        raise ValueError('Rebuild from raw index before applying evidence')
    evidence,errors = parse_pages(pages,events)
    rows = {}
    for acc,e in sorted(events.items()):
        found=evidence[acc]
        result=rows[acc]=dict(form=e['form'],filed=e['filed'],initial_role_check=e['role_check'])
        if not found:
            result.update(status='missing')
        elif len(found)>1:
            result.update(status='conflict')
        elif errors[acc]:
            result.update(status='mismatch',errors=sorted(errors[acc]))
        else:
            cik,role,url=next(iter(found))
            if cik not in members[acc]:
                result.update(status='index_mismatch')
                continue
            tier=e['links'].get(cik,'unmatched')
            result.update(status='verified' if tier=='candidate' else 'excluded',
                          cik=cik,role=role,url=url,tier=tier,
                          symbols=data['companies'].get(cik,{}).get('symbols',[]))
    counts=Counter(r['status'] for r in rows.values())
    return dict(hashes=data['hashes'], checked=len(rows), counts=counts,
                unresolved=len(rows)-counts['verified']-counts['excluded'], rows=rows)

def pending(result, already_seen):
    """Dry-run review queue only. Never mark a notification as delivered here."""
    return {a:r for a,r in result['rows'].items()
            if r['status']=='verified' and a not in already_seen}

def main(sec, world, index, directory):
    data=build(sec,world,index)
    files=sorted((p for p in directory.iterdir() if p.name.isdigit()),key=lambda p:int(p.name))
    if not files:
        raise ValueError('No SEC Atom pages')
    raw=[p.read_bytes() for p in files]
    out=audit(data,index.read_bytes(),raw)
    out['page_hashes']={p.name:hashlib.sha256(b).hexdigest() for p,b in zip(files,raw)}
    print(json.dumps(out,sort_keys=True))

if __name__=='__main__':
    main(*map(Path,sys.argv[1:]))
