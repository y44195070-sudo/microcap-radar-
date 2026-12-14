"""Radar V3 Phase 1. Offline contract checks only. No network, orders or deployment."""
from datetime import datetime, timezone
import hashlib
import json
import re
from urllib.parse import urlsplit

STATES = {'FACT','ESTIMATE','HYPOTHESIS','UNKNOWN'}
UNITS = {'os':'shares','float':'shares','si':'shares','daily_short_volume':'shares',
         'ctb':'pct_year','borrow':'shares','reg_sho':'bool','cash':'USD',
         'atm_remaining':'USD','event':'text','supply':'shares','price':'USD/share'}
SOURCES = {'sec':('sec.gov','data.sec.gov','www.sec.gov'),
           'finra':('api.finra.org','cdn.finra.org'),
           'nasdaq':('www.nasdaqtrader.com','nasdaqtrader.com')}
LIMITS = {'sec':{'os','cash','event','atm_remaining','supply'},
          'finra':{'si','daily_short_volume'}, 'nasdaq':{'reg_sho','event'}}
KEYS = {'metric','state','value','unit','as_of','known_at','retrieved_at','source',
        'url','source_id','sha256','method','reason'}
def require(ok,msg):
    if not ok:
        raise ValueError(msg)

def digest(obj):
    data=json.dumps(obj,ensure_ascii=False,allow_nan=False,sort_keys=True,separators=(',',':'))
    return hashlib.sha256(data.encode()).hexdigest()

def timestamp(s):
    require(isinstance(s,str) and re.fullmatch(
        r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?(?:Z|[+-]\d\d:\d\d)',s),'timestamp')
    return datetime.fromisoformat(s.replace('Z','+00:00')).astimezone(timezone.utc)

def text(s):
    return isinstance(s,str) and bool(s.strip())

def fact(f,cut):
    require(isinstance(f,dict) and set(f)==KEYS,'unsupported fact fields')
    k=f['metric']
    require(k in UNITS and f['unit']==UNITS[k] and f['state'] in STATES,'metric/state/unit')
    require(timestamp(f['retrieved_at'])<=cut,'late retrieval')
    if f['state']=='UNKNOWN':
        require(f['value'] is None and text(f['reason']),'unknown must be explained')
        require(all(f[x] is None for x in ('as_of','known_at','source','url','source_id','sha256','method')),'unknown evidence')
        return
    known=timestamp(f['known_at'])
    require(timestamp(f['as_of'])<=known<=timestamp(f['retrieved_at']),'time order')
    require(text(f['url']),'missing url')
    u=urlsplit(f['url'])
    require(u.scheme=='https' and u.hostname in SOURCES.get(f['source'],())
            and not u.username and not u.password and u.path not in ('','/'),'untrusted source')
    require(text(f['source_id']) and re.fullmatch('[0-9a-f]{64}',f['sha256'] or ''),'provenance')
    require(f['reason'] is None,'unexpected reason')
    if f['state']=='FACT':
        require(f['method'] is None,'fact cannot be derived')
        require(k in LIMITS[f['source']],'unsupported direct fact')
        if f['source']=='finra':
            prefix='consolidatedShortInterest/' if k=='si' else 'CNMSshvol/'
            require(f['source_id'].startswith(prefix),'short dataset mismatch')
            require((k=='si' and u.hostname=='api.finra.org' and u.path.endswith('/consolidatedShortInterest'))
                    or (k=='daily_short_volume' and u.hostname=='cdn.finra.org'
                        and re.fullmatch(r'/equity/regsho/daily/CNMSshvol[0-9]{8}\.txt',u.path)),
                    'short URL mismatch')
    else:
        require(text(f['method']),'missing method')
    v=f['value']
    if k=='event':
        require(text(v),'event text')
    elif k=='reg_sho':
        require(type(v) is bool,'boolean')
    else:
        require(type(v) in (int,float) and 0<=v<float('inf'),'invalid numeric')
    require(f['state']!='HYPOTHESIS' or k=='event','speculation as number')

def build(rows,cutoff,expected,required):
    cut=timestamp(cutoff)
    require(expected and len(set(expected))==len(expected),'empty/duplicate universe')
    require(required and len(set(required))==len(required) and set(required)<=set(UNITS),'invalid metrics')
    out={}
    for row in rows:
        require(set(row)=={'security_id','ticker','facts'},'unexpected fields including outcomes')
        sid=row['security_id']
        require(re.fullmatch(r'[0-9]{10}:[A-Z0-9.-]+',sid) and sid not in out,'identity')
        require(re.fullmatch(r'[A-Z0-9.-]+',row['ticker']),'ticker')
        fields={}
        for f in row['facts']:
            fact(f,cut)
            require(f['metric'] not in fields,'duplicate metric')
            fields[f['metric']]=dict(f)
        require(set(fields)==set(required),'incomplete metric set')
        out[sid]={'ticker':row['ticker'],'fields':fields}
    require(set(out)==set(expected),'universe mismatch')
    require(len({r['ticker'] for r in out.values()})==len(out),'ambiguous ticker')
    body={'schema':1,'cutoff':cutoff,'by_id':out}
    return {'id':digest(body),'body':body}

def verify_views(snapshot,downloaded,observed,plan):
    """plan maps each view to its independent expected (security_id,metric) cells."""
    body=snapshot['body']
    require(digest(body)==snapshot['id'] and digest(snapshot)==digest(downloaded),'origin mismatch')
    require({'home','rankings','discovery','detail'}<=set(plan) and set(observed)==set(plan),'missing/extra view')
    actual={(i,k) for i,row in body['by_id'].items() for k in row['fields']}
    require(set(plan['detail'])==actual,'unverified detail')
    for name,cells in plan.items():
        require(cells and len(set(cells))==len(cells),'empty/duplicate checks')
        wanted=[]
        for sid,k in cells:
            row=body['by_id'][sid]
            f=row['fields'][k]
            wanted.append([sid,row['ticker'],k,f['value'],f['unit'],f['state'],f['as_of'],f['source_id']])
        require(digest(observed[name])==digest({'id':snapshot['id'],'cutoff':body['cutoff'],
                                               'cells':wanted}),'render mismatch '+name)
    return True

def validate_short_interest(rows,settlement):
    """Require nonempty date-filtered, unambiguous rows. Missing symbols stay unknown."""
    from datetime import date
    require(date.fromisoformat(settlement).isoformat()==settlement,'bad date')
    seen=set()
    for r in rows:
        sym=r.get('symbolCode')
        require(text(sym) and sym not in seen,'ambiguous short interest symbol')
        require(r.get('settlementDate')==settlement,'wrong settlement')
        q=r.get('currentShortPositionQuantity')
        require(type(q) is int and q>=0,'bad position')
        seen.add(sym)
    require(seen,'empty short interest')
    return seen

def prior_or_candidate(prior,candidate,downloaded,observed,plan):
    try:
        verify_views(candidate,downloaded,observed,plan)
    except (TypeError,KeyError,ValueError,IndexError) as exc:
        return prior,'BLOCKED',str(exc)
    return candidate,'VERIFIED',None
