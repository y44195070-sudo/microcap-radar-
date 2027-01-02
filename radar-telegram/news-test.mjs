import assert from 'node:assert/strict'
import {active,merge,message} from './news.mjs'
import {execFileSync} from 'node:child_process'
assert.equal(active(Date.parse('2026-12-28T01:00Z')),true)
assert.equal(active(Date.parse('2026-12-28T00:59Z')),false)
assert.equal(active(Date.parse('2027-01-02T01:00Z')),false)
assert.equal(active(Date.parse('2027-01-02T00:59Z')),true)
let s={rows:[],sources:{},start:10}
const feed=(key,ts)=>({name:'G',count:1,rows:[{key,ts,url:key,title:'t',symbols:['ABC']}]})
merge(s,[feed('a',11)],12)
assert.equal(s.rows[0].alert,'history')
merge(s,[feed('b',13),feed('b',13)],14)
assert.equal(s.rows.length,2)
assert.equal(s.rows[0].alert,'pending')
assert.match(message(s.rows[0]),/뉴스.*ABC/)
merge(s,[{name:'G',rows:[],count:0,error:'403'}],15)
assert.equal(s.sources.G.lastOK,14)
execFileSync('python3',['-B','-c',`
from news import *
for name,url in FEEDS.items():
    link='http://www.businesswire.com/news/home/20261230123456/en/title?ref=x' if name==BW else 'https://'+urlsplit(url).netloc+'/news-release/a.html'
    def fixture(t):
        data=f'<rss><channel><item><title>{t}</title><description>(Nasdaq: ABC)</description><link>{link}</link><pubDate>Tue, 29 Dec 2026 08:00 GMT</pubDate></item></channel></rss>'.encode()
        return parse(data,name,{'ABC'},int(datetime(2026,12,29,8,1,tzinfo=timezone.utc).timestamp()))[1]
    assert fixture('Receives FDA approval')[0]['tag']=='호재 후보'
    assert fixture('Pricing of a public offering')[0]['tag']=='악재 후보'
    assert fixture('Plans to obtain FDA approval')[0]['tag']=='판단 보류'
    assert not fixture('Shareholder alert')
    assert not fixture('class action lawsuit')
`])

import {paused} from './news.mjs'
const st={rows:[],sources:{},start:1}
merge(st,[feed('old',5)],7)
const fail={name:'G',count:0,error:'403',delay:300,rows:[]}
merge(st,[fail,{...feed('p',10),name:'P'}],10)
assert.deepEqual(paused(st,309),['G'])
assert.deepEqual(paused(st,310),[])
merge(st,[{...feed('p2',14),name:'P'}],15)
assert.equal(st.rows[0].alert,'pending')
assert.equal(st.sources.G.lastOK,7)
merge(st,[feed('old',5),feed('new',50)],310)
assert.equal(st.sources.G.recoveredAt,310)
assert.equal(st.sources.G.error,undefined)
assert.equal(st.rows.filter(x=>x.alert==='pending').length,2)
assert.equal(st.rows.length,4)
execFileSync('python3',['-B','-c',`
import news,contextlib,json,io
from urllib.error import HTTPError
from unittest.mock import patch
calls=[]
def denied(req,timeout):
    calls.append(req.full_url)
    raise HTTPError(req.full_url,429,'busy',{'Retry-After':'770'},None)
with patch.object(news,'urlopen',denied),contextlib.redirect_stdout(io.StringIO()) as out:
    news.collect(500,{'ABC'},{'PR Newswire',news.BW})
assert len(calls)==1 and json.loads(out.getvalue())[0]['delay']==770
`])
const prior={sources:{A:{lastOK:1}},start:1,rows:[]}
const report={key:'a',url:'a',ts:90,title:'Test Company Announces FDA Approval',symbols:['ABC']}
const bw={name:'Business Wire',count:1,delay:300,rows:[{...report,key:'b',url:'b',source:'Business Wire',symbols:['ABC','XYZ']}]}
merge(prior,[bw,{name:'A',count:1,rows:[{...report,source:'A'}]}],100)
assert.equal(prior.rows.length,1)
assert.equal(prior.rows[0].alert,'pending')
assert.deepEqual(paused(prior,399),['Business Wire'])
assert.deepEqual(paused(prior,400),[])
execFileSync('python3',['-B','-c',`
from news import *
def release(link):
    xml=f'<rss><channel><item><title>Test announces FDA approval of ABC</title><description>(NASDAQ/GM: XYZ)</description><link>{link}</link><pubDate>Wed, 30 Dec 2026 09:14:00 UT</pubDate></item></channel></rss>'
    return parse(xml.encode(),BW,{'XYZ'},1798623036)[1][0]
u='http://www.businesswire.com/news/home/20261229358623/en/Test-Company/'
x=release(u+'?feedref=test')
assert x['url']==u.replace('http:', 'https:') and x['tag']=='호재 후보'
for bad in [u.replace('/en/','/fr/'),u.replace('.com/','.com.invalid/')]:
    try: release(bad)
    except ValueError:continue
    raise AssertionError('invalid link')
`])
assert.match(message({...report,priority:'주요',topic:'FDA 승인',tag:'호재 후보',summary:'승인'}),/뉴스 · 주요.*ABC.*호재 후보\nFDA 승인/)
execFileSync('python3',['-B','-c',`
from news import assess
for title,p,t in [
 ('FDA Approves Product','주요','호재 후보'),
 ('FDA Accepts Application for Review','일반','판단 보류'),
 ('Receives FDA Approval to Begin Clinical Trial','일반','판단 보류'),
 ('Plans to obtain FDA approval','일반','판단 보류'),
 ('Signs Non-Binding Letter of Intent for $10M Contract','일반','판단 보류'),
 ('Wins $12 Million Contract','주요','호재 후보'),
 ('Wins Contract Worth Up to $12 Million','일반','판단 보류'),
 ('Announces Participation in ABC Private Placement','일반','판단 보류'),
 ('Pricing of a Public Offering','주요','악재 후보'),
 ('Announces Reverse Stock Split','주요','판단 보류'),
 ('To Showcase at CES','참고','판단 보류'),
 ('ABC Primary Endpoint Not Met','주요','악재 후보'),
 ('Announces Timing of Earnings Release','참고','판단 보류')]:
    x=assess(title)
    assert (x['priority'],x['tag'])==(p,t),(title,x)
`])
import {index104,link104} from './news.mjs'
const acc='0000000123-26-000001',date='20261220',updated='2026-12-20T15:00:00Z',stamp=Date.parse(updated)/1000
const url='https://www.sec.gov/Archives/edgar/data/123/000000012326000001/'+acc+'-index.htm'
function test104(quote){
 const fields={cik:123,form:'6-K',filed:date}
 return index104({checked:updated,roster:'fa87b6e2fc98e4f4ffe9106ae5bb2c5c7f449b56a7517f64efa0bbbfa3bb776e',rows:{[acc]:{...fields,role:'Filer',updated,url,analysis:{...fields,facts:[['근거 원문',quote]]}}},summary:{stored:1}},'123\tAAA,AAAW\n124\tAA')
}
const item={symbols:['AAA','AAAW'],ts:stamp+60}
const sample=test104('Suspension of Sales of the At-the-Market Offering')
assert.deepEqual(link104(item,sample,stamp),[{date:'2026-12-20',symbol:'AAA',url,labels:['ATM 중단·종료 문구']}])
for(const q of ['conditions warrant its use','DESCRIPTION OF WARRANTS','NASDAQ Warrants exercisable for one share'])assert.deepEqual(link104(item,test104(q),stamp),[])
assert.deepEqual(link104({...item,symbols:['AA']},sample,stamp),[])
assert.deepEqual(link104({...item,ts:stamp-1},sample,stamp),[])
assert.deepEqual(link104({...item,ts:stamp+31*86400},sample,stamp),[])
assert.equal(link104(item,sample,stamp+86401),null)
assert.match(message({...item,title:'test',sec:link104(item,test104('Warrants to purchase shares'),stamp)}),/워런트.*\nhttps:\/\/www.sec.gov/)
import {annual105,deal105,compare105} from './news.mjs'
assert.equal(deal105('Wins $3.5 Million Supply Contract').amount,3500000)
assert.equal(deal105('Secures Over $350,000 in Defense Orders').floor,true)
assert.match(deal105('Wins contract worth up to $8M').note,/한도/)
for(const t of ['Wins C$3M Contract','Secures $2M and $5M Orders','Potential $10 Million Contract','Contract renewal','Wins $4M annual revenue contract','Loses $6M Contract','Wins $5M Contract Subject to Approval','Proposed $5M Orders'])assert.ok(!deal105(t)?.amount,t)
const f105={form:'20-F',val:3000000,fp:'FY',start:'2025-01-01',end:'2025-12-31',filed:'2026-03-12',accn:'0000000123-26-000001'}
const calc105=(rows,unit='USD')=>annual105({cik:123,facts:{'us-gaap':{Revenues:{units:{[unit]:rows}}}}},123,stamp)
assert.equal(calc105([f105]).revenue,3000000)
assert.equal(calc105([f105],'EUR'),undefined)
for(const patch of [{val:0},{filed:'2026-12-21'},{form:'10-Q'},{start:'2025-09-01'}])assert.equal(calc105([{...f105,...patch}]),undefined)
assert.equal(calc105([f105,{...f105,val:2}]),undefined)
assert.match(compare105(deal105('Secures Over $350,000 in Defense Orders'),calc105([f105])).detail,/최소 11.6%/)
for(const t of ['Secures $2 Million Credit Facility to Fund Orders','Secures $2 Million Loan for Purchase Orders','Wins $20–30 Million Contract','Secures $5 Million Canadian Dollars in Orders'])assert.ok(!deal105(t)?.amount,t)
assert.equal(deal105('Wins US$1.25 Million Contract').amount,1250000)
import {compare106} from './news.mjs'
const n106=1798623309
const example106=(title,ts,url)=>({ts,title,url,source:'Business Wire',symbols:['AAA'],alert:'sent'})
const old106=example106('Acme Wins $2 Million Falcon Defense Radar Contract',n106-864000,'old')
const revised106=example106('Acme Wins $5 Million Falcon Defense Radar Contract',n106,'revised')
const similar106=example106('Acme Wins $2 Million Falcon Defense Radar Contract Again',n106-100,'similar')
const archive106=compare106([old106],[],n106)
const compareRows=[revised106,similar106]
const records106=compare106(compareRows,archive106,n106)
assert.equal(revised106.prior.url,'old')
assert.equal(similar106.prior.label,'반복 보도 가능성')
assert.match(message(revised106),/후속 보도 가능성/)
assert.match(revised106.prior.note,/2 Million → \$5 Million/)
assert.equal(revised106.alert,'sent')
assert.equal(compare106(compareRows,records106,n106).length,3)
for(const patch of [{symbols:['BBB']},{symbols:['AAA','BBB']},{ts:n106+1},{ts:n106-31*86400},{title:'Acme Announces Annual Earnings Results'}]){
 compare106([revised106],[{...old106,...patch}],n106)
 assert.equal(revised106.prior,undefined)
}
const fda106=example106('Acme Receives FDA Approval for ZX123 Lung Cancer Treatment',n106,'approval')
compare106([fda106],[{...old106,title:'Acme Submits FDA Application for ZX123 Lung Cancer Treatment'}],n106)
assert.match(fda106.prior.note,/신청·심사 → 승인/)

import {lines109} from './news.mjs'
const one109={...item,symbols:['AAA'],title:'New order',tag:'호재 후보',summary:'수주 발표',source:'Business Wire',url:'https://www.businesswire.com/news/home/123/en'}
const grade109=q=>lines109(one109,test104(q),stamp+60).join('\n')
const atm109='Under our ATM sales agreement the remaining sales capacity was $2 million.'
assert.match(grade109(atm109),/희석 주의.*\n.*ATM.*\$2,000,000/)
assert.match(grade109('Under the SEPA, the investor buys at a 4% discount to VWAP.'),/위험 높음.*\n.*ELOC.*4%/)
assert.match(grade109('The convertible notes have a conversion price of 85% of the lowest VWAP.'),/위험 높음.*\n.*15%/)
assert.match(grade109('A full ratchet resets the exercise price of warrants.'),/희석 주의/)
assert.match(grade109('Warrants were fully exercised.'),/확인 필요/)
assert.match(grade109('Our ATM sales agreement was terminated.'),/종료/)
assert.doesNotMatch(grade109('The ELOC purchase price is 100% of VWAP.'),/위험 높음/)
assert.match(lines109(item,sample,stamp)[0],/여러 종목/)
assert.match(lines109(one109,null,stamp)[0],/미확인/)
assert.match(lines109(one109,sample,stamp+86401)[0],/미확인/)
assert.match(lines109({...one109,ts:stamp-1},sample,stamp)[0],/근거 부족/)
const db109=test104(atm109)
const full109=message({...one109,sec:link104(one109,db109,stamp)},db109,stamp)
assert.equal(full109.split(url).length,2)
assert.ok(full109.includes(one109.url))
assert.ok(message({...one109,title:'a'.repeat(6000)},db109,stamp).length<=4000)
db109.index.get(123).push(...sample.index.get(123))
assert.doesNotMatch(lines109(one109,db109,stamp).join(' '),/희석 주의/)
console.log('Telegram news risk checks passed')

import {enrich105,rank110} from './news.mjs'
const row110=title=>({...one109,title,topic:'계약·수주',priority:'주요',alert:'pending'})
const score110=(title,revenue=10000000)=>{
 const x=row110(title),d=deal105(title)
 x.deal=d.amount?compare105(d,{revenue,end:'2025-12-31'}):d
 rank110(x)
 return x
}
for(const [amount,tier] of [[999999,1],[1000000,2],[2999999,2],[3000000,3]]){
 const x=score110('Wins $'+amount+' Supply Contract')
 assert.equal(x.deal.tier,tier)
 assert.equal(x.priority,tier===1?'일반':'주요')
 assert.equal(x.alert,'pending')
}
assert.match(score110('Wins $999999 Contract').deal.detail,/10% 미만/)
assert.match(score110('Wins $2999999 Contract').deal.detail,/30% 미만/)
assert.equal(score110('Wins $5M Multi-Year Contract').priority,'일반')
assert.equal(score110('Wins $5M 24-month Contract').priority,'일반')
assert.equal(score110('Wins $5M One-Year Contract').priority,'주요')
assert.equal(score110('Wins $5M Contract',0).priority,'일반')
assert.equal(score110('Wins Contract Worth Up To $5M').tag,'판단 보류')
assert.equal(score110('Wins $5M Conditional Contract').tag,'판단 보류')
assert.equal(score110('Wins over $500K Contract').deal.tier,null)
assert.match(score110('Wins Over $3M Contract').deal.note,/최소 대규모/)
assert.equal(score110('Wins approximately $5M contract').priority,'일반')
const original110=globalThis.fetch
try{
 const x=row110('Wins $1.5 Million Contract')
 globalThis.fetch=async()=>Response.json({cik:123,facts:{'us-gaap':{Revenues:{units:{USD:[f105]}}}}})
 await enrich105([x],db109,stamp,'test')
 assert.match(message(x,db109,stamp),/대규모.*\n.*50%/)
 assert.equal(x.priority,'주요')
 globalThis.fetch=async()=>{throw Error()}
 const y=row110('Wins $2M Contract')
 await enrich105([y],db109,stamp,'test')
 assert.match(y.deal.detail,/판단 보류/)
 assert.equal(y.priority,'일반')
 assert.equal(y.alert,'pending')
}finally{globalThis.fetch=original110}
console.log('Revenue tiers and Telegram integration passed')
const news111={tag:'호재 후보',symbols:['ABC'],ts:12,title:'test'}
assert.match(message(news111,null,13,['수급 조건 3/3 충족']),/수급 조건 3\/3 충족/)
assert.doesNotMatch(JSON.stringify(news111),/수급/)
const high112={...one109,topic:'계약·수주',deal:{amount:300,revenue:1000,tier:3}}
assert.match(message(high112,test104(atm109),stamp+60),/호재 강도 강함 · 희석 주의/)
assert.match(message(high112,null,stamp),/호재 강도 강함 · 희석 미확인/)
assert.match(message({...high112,prior:{label:'반복 보도 가능성',ts:stamp-60}},null,stamp),/호재 강도 판단 보류/)
assert.doesNotMatch(message({...high112,tag:'악재 후보'},null,stamp),/호재 강도/)
import {freeze115} from './news.mjs'
const book115={rows:[],read:()=>({float:12345})}
const x115={...high112,ts:stamp+2}
book115.rows=freeze115(book115,[x115,x115],test104(atm109),stamp+60)
assert.equal(book115.rows.length,1)
assert.equal(book115.rows[0].risk.level,2)
book115.read=()=>{throw Error('immutable')}
assert.deepEqual(freeze115(book115,[x115],null,stamp+70),book115.rows)
assert.equal(freeze115(book115,[],null,stamp+91*86400).length,0)
assert.equal(freeze115({read:()=>({}),rows:[]},[{...x115,ts:stamp-1}],test104(atm109),stamp+60)[0].risk,undefined)
