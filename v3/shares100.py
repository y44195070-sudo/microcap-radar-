import os,json,re,time,urllib.request,urllib.error,sys
from datetime import datetime,timezone
from pathlib import Path
def latest(rows):
    if not rows:return
    end=max(x['end'] for x in rows)
    same=[x for x in rows if x['end']==end]
    if len({x['val'] for x in same})!=1:return
    x=max(same,key=lambda x:x['filed'])
    if type(x['val']) is int and x['val']>0 and end<=x['filed']:
        return {k:x[k] for k in ['val','end','filed','accn']}
if __name__=='__main__':
    target=Path(sys.argv[1])
    ua=os.environ['SEC_USER_AGENT'].strip()
    if '@' not in ua:sys.exit('Missing SEC contact')
    ids=set()
    for path in ['/tmp/cb.json','/tmp/warrants.json']:
        for v in json.loads(Path(path).read_text())['rows'].values():
            if (v.get('activity') or v.get('docs')) and type(v.get('cik')) is int:ids.add(str(v['cik']))
    old=json.loads(target.read_text())['rows'] if target.exists() else {}
    rows={k:v for k,v in old.items() if k in ids}
    count=0
    for k in sorted(ids,key=lambda k:(rows.get(k,{}).get('checked',''),k))[:100]:
        url=f'https://data.sec.gov/api/xbrl/companyconcept/CIK{int(k):010d}/dei/EntityCommonStockSharesOutstanding.json'
        time.sleep(.5)
        try:
            with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':ua}),timeout=12) as res:
                data=json.load(res)
            if int(data['cik'])!=int(k):continue
            value=latest(data['units'].get('shares',[]))
            count+=1
        except urllib.error.HTTPError as e:
            if e.code in (403,429):break
            if e.code!=404:continue
            value=None
        except (KeyError,OSError,ValueError):continue
        rows[k]=dict(checked=datetime.now(timezone.utc).isoformat(),fact=value)
    if not count:sys.exit('No SEC data retrieved')
    print('checked',len(rows),'of',len(ids),'usable',sum(bool(x['fact']) for x in rows.values()))
    target.write_text(json.dumps(dict(rows=rows)))
