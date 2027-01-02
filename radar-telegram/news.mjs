import {readFileSync,writeFileSync,existsSync} from 'node:fs'
import {execFileSync} from 'node:child_process'
import {setTimeout as sleep} from 'node:timers/promises'
import {unlock} from './telegram.mjs'
import {fileURLToPath} from 'node:url'
const dir=fileURLToPath(new URL('.',import.meta.url))
export function active(ms){
 const d=new Date(ms+32400000),h=((d.getUTCDay()+6)%7)*24+d.getUTCHours()
 return h>=10&&h<130
}
export function paused(state,now){
 return Object.keys(state.sources).filter(n=>state.sources[n].retryAt>now)
}
function sameRelease(a,b){
 if(a.key===b.key||a.url===b.url)return true
 if(a.source===b.source||!a.title||!b.title||Math.abs(a.ts-b.ts)>86400)return false
 const normalize=t=>t.toLowerCase().replace(/[^\p{L}\p{N}]+/gu,'')
 return a.symbols.some(s=>b.symbols.includes(s))&&normalize(a.title)===normalize(b.title)
}
export function merge(state,feeds,now){
 for(const f of [...feeds].sort((a,b)=>Number(!!state.sources[b.name]?.lastOK)-Number(!!state.sources[a.name]?.lastOK))){
  const old=state.sources[f.name]||{}
  state.sources[f.name]={checked:now,format:f.format,count:f.count,error:f.error,lastOK:f.count?now:old.lastOK,
   retryAt:f.delay?now+f.delay:undefined,
   failedSince:f.count?undefined:old.failedSince||now,
   recoveredAt:f.count&&old.error?now:old.recoveredAt,
   attempts:(old.attempts||0)+1, failures:(old.failures||0)+(f.count?0:1)}
  for(const x of f.rows){
   const existing=state.rows.find(y=>sameRelease(y,x))
   if(existing)continue
   state.rows.push({...x,alert:old.lastOK&&x.ts>=state.start&&x.ts>=now-3600?'pending':'history'})
  }
 }
 state.rows=state.rows.filter(x=>x.ts>=now-604800).sort((a,b)=>b.ts-a.ts).slice(0,500)
 for(const x of state.rows)if(x.alert==='pending'&&x.ts<now-3600)x.alert='history'
 return state
}
export function index104(feed,tsv){
 if(feed?.roster!=='fa87b6e2fc98e4f4ffe9106ae5bb2c5c7f449b56a7517f64efa0bbbfa3bb776e'||!feed.rows||Object.keys(feed.rows).length!==feed.summary.stored||!Number.isFinite(Date.parse(feed.checked)))throw Error('monitor schema')
 const ids=new Map(),index=new Map()
 for(const line of tsv.trim().split(/\r?\n/)){
  const [id,syms]=line.split('\t')
  for(const s of syms.split(','))ids.set(s,ids.has(s)&&ids.get(s)!==+id?0:+id)
 }
 for(const [key,r] of Object.entries(feed.rows)){
  const a=r.analysis
  if(r.role!=='Filer'||!a||!Array.isArray(a.facts)||a.cik!==r.cik||a.form!==r.form||a.filed!==r.filed||!/^\d{10}-\d\d-\d{6}$/.test(key)||!Number.isSafeInteger(r.cik)||!/^\d{8}$/.test(r.filed))continue
  const url='https://www.sec.gov/Archives/edgar/data/'+r.cik+'/'+key.replaceAll('-','')+'/'+key+'-index.htm'
  const time=Date.parse(r.updated)/1000
  if(url!==r.url||!Number.isFinite(time)||time>Date.parse(feed.checked)/1000)continue
  const tags=[]
  for(const pair of a.facts){
   if(!Array.isArray(pair)||!String(pair[0]).endsWith('원문'))continue
   const q=String(pair[1])
   if(/Nasdaq|New York Stock Exchange|NYSE|table of contents|description of warrants|trading symbol/i.test(q))continue
   if(/\bat.the.market (?:equity|sales|offering|issuance|program)|\bATM (?:offering|sales|agreement|program)/i.test(q))
    tags.push(/suspend|suspension|terminat|expir|cancel|no longer/i.test(q)?'ATM 중단·종료 문구':'ATM 장내 매각')
   if(/\bwarrants?\b/i.test(q)&&/exercise price|exercisable|warrants? to (?:purchase|acquire)|pre.funded warrants?|warrant shares|cashless exercise/i.test(q))
    tags.push(/expired|terminated|fully exercised|no longer outstanding/i.test(q)?'워런트 종료·행사 문구':'워런트')
   if(/unregistered sales of equity securities|issued and sold.{0,100}shares|public offering of .{0,65}shares|registered direct offering of .{0,65}shares/i.test(q))tags.push('주식 발행·매각')
   if(/\bconvertible (?:senior |secured |promissory )*(?:notes?|debentures?|preferred stock|bonds?)\b/i.test(q))tags.push('전환증권')
  }
  const signals=risks109(a.facts)
  if(!tags.length&&!signals.length)continue
  const date=r.filed.replace(/^(....)(..)(..)$/,'$1-$2-$3')
  if(!index.has(r.cik))index.set(r.cik,[])
  index.get(r.cik).push({time,date,url,signals,tags:[...new Set(tags)]})
 }
 return {ids,index,checked:Date.parse(feed.checked)/1000}
}
export function link104(x,db,now){
 if(!db||db.checked>now+300||now-db.checked>86400)return null
 const matches=[],seen=new Set()
 for(const symbol of x.symbols){
  const id=db.ids.get(symbol)
  if(!id||seen.has(id))continue
  seen.add(id)
  const used=new Set()
  for(const r of (db.index.get(id)||[]).filter(y=>y.time<=x.ts&&x.ts-y.time<=30*86400).sort((a,b)=>b.time-a.time)){
   const labels=r.tags.filter(t=>!used.has(t.split(' ')[0]))
   if(!labels.length)continue
   for(const t of labels)used.add(t.split(' ')[0])
   matches.push({symbol,date:r.date,url:r.url,labels})
  }
 }
 return matches
}
const usd105=v=>'$'+v.toLocaleString('en-US',{maximumFractionDigits:2})
export function deal105(t){
 if(!/\b(?:contracts?|purchase orders?|orders?|contracted)\b/i.test(t)||/\b(?:court|executive|restraining|delisting) orders?\b/i.test(t))return
 const hold=note=>({note})
 if(/\b(?:conditional|indicative|non.binding|unfunded|anticipated|projected|possible|prospective|preliminary|definitive agreement to negotiate|IDIQ|indefinite.delivery|blanket|memorandum of understanding|minimum guarantee not|subject to|pending|proposed|options?|potentially|contingent|may be|could be|can reach|can total|valued at as much as)\b/i.test(t))return {...hold('조건부 계약 · 확정 주문액 비교 보류'),conditional:true}
 if(/\b(?:cumulative|pipeline|backlog|consortium|joint venture|market opportunity|contract vehicle|total addressable|per annum|per quarter|monthly|quarterly|per day|per week)\b/i.test(t))return hold('회사에 귀속되는 이번 계약 총액 미확인')
 if(/\b(?:up to|ceiling|maximum|as much as|not to exceed)\b/i.test(t)&&/\b(?:potential|option|proposed|framework)\b/i.test(t))return hold('조건부 계약 한도 · 확정 주문액 미확인')
 if(/\b(?:proposed|pending|pipeline|potential|expected|anticipates?|expects?|non.binding|letter of intent|mou|could|may|plans?|option(?:al|s)?|framework|subject to|contingent|estimated|cancell?ed|terminat\w*|loses|fails?|seeking|if|not|backlog|targets?|bid|demand forecast|intends?|cancel\w*|withdraw\w*|contracted and|guidance|dispute|termination|expir\w*|opportunit\w*|seeks?|worth between|eligible|forecast|estimates?|to win|to receive|to sign|to secure)\b/i.test(t))return hold('제안·조건이 섞여 있어 확정 수주액 비교를 보류했어요.')
 if((t.match(/\$/g)||[]).length!==1||/(?:[a-z]|\d)\$|(?:CAD|AUD|HKD|NZD|SGD|EUR|CNY|GBP)\b|[€£¥]|(?:\d|million|billion)\s*(?:-|–|to)\s*\d/i.test(t.replace(/\bUS\$/gi,'$')))return hold('단일 달러 수주액을 확인할 수 없어요.')
 const m=t.match(/(?:US)?\$\s*(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?\s*(billion|million|thousand|bn|mm|m|b|k)?(?![\w,]|\.\d)/i)
 if(!m||/\d\s+(?:bn|million|billion|thousand)\s*(?:to|-)\s*\d/i.test(t)||/\b(?:per (?:share|year|month|unit)|annualized|annually|annual recurring|valuation|credit|debt|loan|loans|working capital|facility|funding|grant|cash flow|convertible|financing|offering|market cap|revenue|investment|raises?|profit|savings|contractor)\b/i.test(t))return hold('계약 총액을 구분하기 어려워요.')
 const amount=Math.round(Number(m[1].replaceAll(',','')+(m[2]||''))*({billion:1e9,bn:1e9,b:1e9,million:1e6,mm:1e6,m:1e6,thousand:1000,k:1000}[m[3]?.toLowerCase()]||1)*100)/100
 if(/\b(?:Canadian|Australian|Singapore|Hong Kong|New Zealand) dollars?\b/i.test(t))return hold('달러 통화 단위를 확인해야 해요.')
 if(!(amount>0&&amount<=1e13))return hold('금액 확인 필요')
 const before=t.slice(0,m.index),after=t.slice(m.index+m[0].length)
 if(/\b(?:up to|ceiling|maximum|as much as|not to exceed)\b/i.test(t))return hold('계약 한도 '+usd105(amount)+' · 확정 주문액은 미확인')
 if(!/\b(?:wins?|won|awarded|secures?|secured|receives?|received|signs?|signed|lands?|landed|books?|booked|obtains?|obtained)\b/i.test(t)||!(/^(?:\s+|-)(?:[\w-]+ ){0,6}(?:orders?|contracts?)\b/i.test(after)||/\b(?:orders?|contracts?)\b.{0,48}$/i.test(before)))return hold('수주 여부나 금액의 용도를 확인해야 해요.')
 if(/^\s*(?:[-–—]\s*\d|to\s+\d|trillion\b|billion\b|million\b|thousand\b|USD per\b)/i.test(after)||/\b(?:under|almost|less than|approaching|close to|upwards of)\s*$/i.test(before))return hold('금액 범위 또는 단위 확인 필요')
 const floor=/(?:more than|over|exceeding|in excess of|at least|greater than)\s*$/i.test(before)||/^\s*\+/.test(after)
 if(/\b(?:about|approx\w*|nearly|in the region of|roughly|less than|below|around|range|between)\b/i.test(t))return hold('추정 금액 · 확정 수주액 비교 보류')
 return {amount,floor,long:/\b(?:multi[ -]?year|long[ -]?term|years|(?:[2-9]|\d{2,}|two|three|four|five|six|seven|eight|nine|ten)[ -]?years?|(?:1[3-9]|[2-9]\d|\d{3,})[ -]?months?)\b/i.test(t),note:'발표 수주액 '+usd105(amount)+(floor?' 이상':'')+(/\b(?:multi.year|years?|\d+.year|long.term)\b/i.test(t)?' · 장기 계약 가능':'')}
}
export function annual105(data,id,ts){
 if(+data.cik!==id)return
 const day=new Intl.DateTimeFormat('sv-SE',{timeZone:'America/New_York'}).format(ts*1000)
 const list=[]
 let latest=''
 for(const tax of ['us-gaap','ifrs-full']){
  for(const [concept,entry] of Object.entries(data.facts?.[tax]||{})){
   for(const unit of Object.values(entry.units||{}))for(const f of unit){
    if(!/^(10-K|20-F|40-F)(\/A)?$/.test(f.form)||f.fp!=='FY'||!f.filed||f.filed>=day||!f.end||f.end>f.filed||!/^\d{10}-\d\d-\d{6}$/.test(f.accn))continue
    const days=(Date.parse(f.end)-Date.parse(f.start))/86400000
    if(!(days>=350&&days<=379)||ts-Date.parse(f.end)/1000>550*86400)continue
    if(f.end>latest)latest=f.end
    if(unit===entry.units.USD&&['Revenues','RevenueFromContractWithCustomerExcludingAssessedTax','SalesRevenueNet','Revenue'].includes(concept))list.push(f)
   }
  }
 }
 const current=list.filter(f=>f.end===latest).sort((a,b)=>b.filed.localeCompare(a.filed))
 const f=current[0]
 if(!f||!Number.isFinite(f.val)||f.val<=0||current.some(y=>y.filed===f.filed&&y.val!==f.val))return
 return {end:f.end,revenue:f.val,url:'https://www.sec.gov/Archives/edgar/data/'+id+'/'+f.accn.replaceAll('-','')+'/'+f.accn+'-index.htm'}
}
export function compare105(d,f){
 if(!Number.isFinite(f?.revenue)||f.revenue<=0||!Number.isFinite(d.amount)||d.amount<=0)return {...d,detail:'규모 판단 보류 · 비교 가능한 SEC 연매출 미확인'}
 const ratio=d.amount/f.revenue*100
 const tier=Math.round(d.amount*100)*10>=Math.round(f.revenue*100)*3?3:Math.round(d.amount*100)*10>=Math.round(f.revenue*100)?2:1
 const pct=ratio<0.1?(d.floor?'하한 0.1% 미만':'0.1% 미만'):
  !d.floor&&tier===1&&ratio>=9.95?'10% 미만':!d.floor&&tier===2&&ratio>=29.95?'30% 미만':
  (d.floor?'최소 ':'약 ')+(d.floor?Math.max([0,0,10,30][tier],Math.floor(ratio*10)/10):ratio).toLocaleString('ko-KR',{maximumFractionDigits:1})+'%'
 const label=d.long?'기간별 매출 확인 필요':d.floor&&tier===1?'상한 미확인':
  (d.floor?'최소 ':'')+['','소규모','중규모','대규모'][tier]
 return {...d,...f,tier:d.long||d.floor&&tier===1?null:tier,
  note:label+' · '+d.note,
  detail:f.end+' 결산 연매출 '+usd105(f.revenue)+' 대비 '+pct+' · '+(d.long?'장기 계약 총액으로 연간 매출과 달라요.':'매출 반영 시점과 금액은 달라질 수 있어요.')}
}
export function rank110(x){
 if(x.topic!=='계약·수주'||x.tag!=='호재 후보')return
 const d=x.deal
 if(d?.conditional||/계약 한도|조건이 섞여/.test(d?.note||'')){
  x.tag='판단 보류';x.topic='조건부 계약';x.summary='실제 주문이 확정된 금액을 확인해야 해요.'
 }
 x.priority=d?.tier>=2?'주요':'일반'
}
export async function enrich105(rows,db,now,ua){
 let budget=3
 for(const x of rows){
  const d=deal105(x.title)
  if(!d){delete x.deal;continue}
  if(!d.amount){x.deal=d;continue}
  const id=x.symbols.length===1&&db?.ids.get(x.symbols[0])
  if(!id){x.deal={...d,detail:'단일 발행사 확인 필요'};continue}
  if(x.deal?.id===id&&x.deal.version110===1&&(x.deal.revenue||x.deal.retry>now))continue
  x.deal={...compare105(d),id,version110:1}
  if(!ua||!budget)continue
  budget--
  try{
   const res=await fetch('https://data.sec.gov/api/xbrl/companyfacts/CIK'+String(id).padStart(10,'0')+'.json',{redirect:'error',headers:{'User-Agent':ua},signal:AbortSignal.timeout(6000)})
   if(!res.ok){if([403,429].includes(res.status))budget=0;throw Error()}
   const f=annual105(await res.json(),id,x.ts)
   x.deal={...compare105(d,f),id,version110:1,retry:now+86400}
  }catch{x.deal.retry=now+1800}
  await sleep(250)
 }
 for(const x of rows)rank110(x)
}
const day106=86400
const omit106=new Set(('the and from with that for into new its this over under inc corp corporation holdings announces announce announced reports announces update provides news release press today company announces limited ltd group announces secures wins receives awarded award signs signed million billion thousand contract contracts orders order agreement supply purchase announces shares common offering public pricing closing private placement announces phase study trial clinical results fda approval submits application approves submission granted completed completes initiates announces launches approved annual earnings financial fiscal quarter year first second third fourth full quarterly').split(' '))
function terms106(t){
 return new Set((t.toLowerCase().match(/[a-z][a-z0-9-]{2,}/g)||[]).filter(s=>!omit106.has(s)))
}
function stage106(t){
 const rules=[
 [/\b(?:terminat\w+|cancel\w+|withdraw\w+|failed|fails|denied|reject\w+|not approved|did not meet|discontinued)\b/i,'중단·부정 문구'],
 [/\b(?:proposed|plans?|intends?|seeks?|potential|pending|non.binding|mou|letter of intent)\b/i,'계획·협의'],
 [/\b(?:submits?|submission|submitted|files?|under review|accepts? for review)\b/i,'신청·심사'],
 [/\b(?:fda approves|receives? (?:u.s. )?fda approval|announces fda approval)\b/i,'승인 언급'],
 [/\b(?:top.line|topline|primary endpoint|trial results)\b/i,'임상 결과'],
 [/\b(?:initiates?|begins?|first patient|commences?)\b/i,'착수'],
 [/\b(?:closes|closing|completes?|completed)\b/i,'완료 언급'],
 [/\b(?:pricing|prices)\b/i,'가격 발표'],
 [/\b(?:wins?|award(?:ed)?|secures?|signs?|signed|receives?)\b/i,'수주·체결 등']]
 return rules.find(([rx])=>rx.test(t))?.[1]
}
function changes106(a,b){
 const out=[]
 const nums=t=>(t.match(/(?:US)?\$\s*[\d,.]+(?:\s*(?:million|billion|thousand|bn|mm|[kmb])\b)?|\d+(?:\.\d+)?%(?:[-–]\d+(?:\.\d+)?%)?|\bphase\s+[1-4iv]+[ab]?\b/gi)||[]).join(', ').slice(0,70)
 const from=nums(a),to=nums(b)
 if(from&&!to)out.push('이전 제목에만 수치·단계 표기 ('+from+')')
 else if(from!==to)out.push('제목 수치·단계 '+(from||'표기 없음')+' → '+(to||'표기 없음'))
 const old=stage106(a),next=stage106(b)
 if(old!==next)out.push('진행 표현 '+(old||'미표기')+' → '+(next||'미표기'))
 if(/\b(?:additional|follow.on|renewal|extension|amend\w*|correction|expands?|new order|revised|second order|further|expansion)\b/i.test(b))out.push('추가·갱신 또는 정정 문구 확인')
 return out
}
export function compare106(rows,archive,now){
 const all=new Map(),bySymbol=new Map()
 for(const {ts,title,url,source,symbols} of [...archive,...rows]){
  if(ts>=now-37*day106&&ts<=now+120&&title&&url&&symbols?.length===1)all.set(url,{ts,title,url,source,symbols})
 }
 const saved=[...all.values()].sort((a,b)=>b.ts-a.ts).slice(0,10000)
 for(const x of saved){
  const id=x.symbols[0]
  if(!bySymbol.has(id))bySymbol.set(id,[])
  bySymbol.get(id).push(x)
 }
 for(const x of rows){
  delete x.prior
  if(x.symbols.length!==1)continue
  const a=terms106(x.title),matches=[]
  for(const y of bySymbol.get(x.symbols[0])||[]){
   if(x.ts<=y.ts||x.ts-y.ts>30*day106||x.url===y.url)continue
   const b=terms106(y.title),shared=[...a].filter(s=>b.has(s)),common=shared.length
   const subject=t=>t.split(/\b(?:announces?|sees|reports?|secures?|receives?|wins?|provides?|submits?|obtains?|begins?|signs?|initiates?)\b/i)
   const parts=subject(x.title),prior=subject(y.title)
   if(parts.length>1&&prior.length>1&&!shared.some(s=>terms106(parts.slice(1).join(' ')).has(s)&&terms106(prior.slice(1).join(' ')).has(s))&&x.title!==y.title)continue
   const same=x.title.toLowerCase()===y.title.toLowerCase()
   if(!same&&(common<3||common/Math.min(a.size,b.size)<0.75||common/Math.max(a.size,b.size)<0.45))continue
   matches.push(y)
  }
  if(!matches.length)continue
  const first=matches.at(-1),changes=changes106(first.title,x.title)
  x.prior={ts:first.ts,url:first.url,title:first.title,source:first.source,
   label:changes.length&&!changes.every(c=>c.startsWith('이전 제목에만'))?'후속 보도 가능성':'반복 보도 가능성',
   note:changes.join(' · ')||'제목에서 새 수치나 단계 변화를 찾지 못했어요.'}
 }
 return saved
}
function priorLines106(p){
 if(!p)return []
 const when=new Date(p.ts*1000+32400000).toISOString().slice(0,16).replace('T',' ')
 return [p.label+' · 수집 내 첫 유사 기사 '+when+' 한국시간',p.note,p.url]
}
// Same clause parsers as Radar V3 release 108.
const mark96=/\b(?:ATM|at[ -]the[ -]market|open market sales? agreement)\b/i
const amount96=String.raw`((?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?: (?:million|billion|thousand))?)(?!\d|[.,]\d|%|[a-z])`
function format96(raw){
 const [n,u]=raw.toLowerCase().split(' ')
 const v=Number(n.replaceAll(',',''))*({million:1e6,billion:1e9,thousand:1e3}[u]||1)
 return Number.isFinite(v)&&v<=Number.MAX_SAFE_INTEGER?v.toLocaleString('en-US',{maximumFractionDigits:6}):''
}
function parse96(s,context=false,filed=''){
 if(typeof s!=='string'||s.length>1400||/priced at[ -]the[ -]market|automated teller|\b(?:would|could|hypothetical|assuming|assumed|unless|if|prohibited)\b|upon termination/i.test(s))return []
 const direct=mark96.test(s)
 if(!direct&&!(context&&/\b(?:sales? agreement|equity distribution agreement)\b/i.test(s)))return []
 const rows=[],match=rx=>s.match(new RegExp(rx,'i'))
 const stock=/preferred stock|preferred shares/i.test(s)?'우선주':/common stock|common shares|ordinary shares/i.test(s)?'보통주':/\bADSs?\b/i.test(s)?'예탁증권':'주식 종류 확인 필요'
 const period=s.match(/\b(?:through|as of|during the [\w -]{1,40} ended|for the [\w -]{1,40} ended) [a-z]+ \d{1,2}, 20\d{2}/i)?.[0]||''
 function put(type,value){rows.push({type,value,stock,period,s})}
 const effective=s.match(/^Termination of the (?:Open Market |ATM )?Sales? Agreement was effective ([a-z]+ \d{1,2}, 20\d\d)\.?$/i)
 if(effective){
  const date=new Date(effective[1]+' UTC')
  if(Number.isFinite(+date)&&date.toLocaleDateString('en-US',{month:'long',day:'numeric',year:'numeric',timeZone:'UTC'}).toLowerCase()===effective[1].toLowerCase()){
   const iso=date.toISOString().slice(0,10)
   if(/^\d{4}-\d\d-\d\d$/.test(filed)&&iso<=filed)put('종료 공시','매각 계약 종료일 '+iso)
   else put('종료 예정','매각 계약 종료일 확인 필요 · '+iso)
  }
  return rows
 }
 if(/\bgave notice to terminate the (?:Open Market |ATM )?Sales? Agreement\b/i.test(s)){
  put('종료 통지','종료 의사를 알렸어요. 실제 종료일은 별도 확인이 필요해요.');return rows
 }
 if(/\b(?:we|company) (?:has |have )?terminated (?:its |our |the )?(?:ATM |at.the.market )?(?:prospectus supplement|sales? agreement|offering agreement|program)|(?:ATM |sales? |offering )(?:agreement|program) (?:was|has been) terminated\b/i.test(s)){
  put('종료 공시',/terminated (?:the )?ATM prospectus supplement/i.test(s)?'해당 투자설명서에 따른 모집 종료':'매각 계약·프로그램 종료 문구 확인');return rows
 }
 const money=String.raw`(?:approximately |about )?\$\s*`+amount96
 const rem=match('(?:remaining (?:offering |sales? )?capacity (?:of |was |is )?|remaining (?:amount|balance) of |remaining aggregate (?:offering|sales) price of )'+money)||
 match(money+' (?:of (?:our )?(?:common stock|ordinary shares|shares) )?(?:remained available|remains available|remaining (?:available |under)|available for (?:issuance|sale) under)')
 if(rem&&direct&&!/no remaining|not available|not remaining|did not|may have|would have|base prospectus|shelf|revolving|credit facility|commission/i.test(s))put('잔여 한도',(/approximately|about/i.test(rem[0])?'약 ':'')+'$'+format96(rem[1]))
 const none=/\bno shares (?:of (?:common stock |our common stock ))?(?:have been |were |had been )(?:issued (?:or|and) )?sold|\b(?:we|company) (?:have |has |had )?not sold any shares/i.test(s)
 const sold=match('(?:we|company|issuer) (?:have |had |has )?(?:issued and )?sold (?:a total of |an aggregate of )?(?:approximately )?'+amount96+' (?:common |ordinary |preferred )?shares')||
 match('(?:approximately )?'+amount96+' (?:common |ordinary |preferred )?shares(?: of (?:our )?common stock)? (?:were|have been|had been) sold')
 if(none)put('매각 없음','해당 기간 매각 없음')
 else if(sold&&!/not sold|sold by|selling (?:stock|share)holders?|may be sold|to be sold|up to|shall|\bwill\b/i.test(s)){
  const gross=match('gross proceeds (?:of |were |totaling )?'+money),net=match('net proceeds (?:of |were |totaling )?'+money)
  const details=[(/approximately/i.test(sold[0])?'약 ':'')+format96(sold[1])+'주']
  for(const [name,m] of [['매각 총액',gross],['순수입',net]])if(m)details.push(name+' '+(/approximately|about/i.test(m[0])?'약 ':'')+'$'+format96(m[1]))
  put('매각 실적',details.join(' · '))
 }
 const cap=match('up to (?:a maximum aggregate offering price of )?'+money)
 const linked=/at.the.market offering of up to \$|up to \$[\d,.]+ of (?:ordinary |common )?shares under an at.the.market/i.test(s)
 if(direct&&cap&&!rem&&(linked||!/base prospectus|\bshelf\b/i.test(s))&&!/reimbursement|commission|expenses|warrants|private placement|terminated/i.test(s)&&
 (s.match(/up to (?:a maximum aggregate offering price of )?\$/ig)||[]).length===1&&/shares|aggregate (?:offering|sales) price/i.test(s))put('모집 한도','최대 $'+format96(cap[1])+' · 잔여액 미확인')
 return rows
}
const mark97=/\b(?:ELOC|SEPA|equity line(?: of credit)?|equity purchase facility|standby equity (?:purchase|distribution))\b/i
function parse97(s){
 if(typeof s!=='string'||s.length>1400||/prohibition on|prohibited from|original issue discount|convertible|promissory|principal amount|exercise price|conversion price|warrants?|assuming|hypothetical|revolving credit|would have|could have/i.test(s))return []
 const direct=mark97.test(s),out=[]
 const put=(type,value,stock='')=>out.push({s,type,value,stock})
 if(direct&&/exercised its contractual right to terminate|(?:has |have )?terminated (?:its |our |the )?(?:ELOC|SEPA|equity line|equity purchase)|(?:agreement|facility) (?:was|has been) terminated/i.test(s)){
  put('종료 공시','계약 종료 문구 · 종료일 확인 필요')
  return out
 }
 if(/had the right|[Ii]f |would be|not available|no remaining|prior to termination|upon termination/i.test(s))return out
 const match=p=>s.match(new RegExp(p,'i'))
 const dollars=String.raw`(?:approximately |about )?\$\s*`+amount96
 const remaining=match('(?:remaining (?:purchase |available )?(?:commitment|capacity|amount|balance)(?: amount)? (?:of |is |was )?)'+dollars)||
 match(dollars+' (?:remained available|remains available|remaining (?:available |under)|available for (?:issuance|sale) under)')
 if(direct&&remaining&&!/registered for resale|resale registration|initial available|commitment fee|subject to increase/i.test(s)){
  put('잔여 한도',(/approximately|about/i.test(remaining[0])?'약 ':'')+'$'+format96(remaining[1])+' · 공시 기준')
 }
 const cap=match('up to '+dollars)
 if(!remaining&&direct&&cap&&!/resale|registration statement|registered|selling stockholder may|per (?:put|purchase|advance)|daily|fee|initial available|additional amount|\(i\)/i.test(s)&&
 (s.match(/up to \$/ig)||[]).length===1&&/aggregate (?:gross proceeds|amount|purchase price)|total commitment|newly issued common stock|total purchase/i.test(s)){
  put('계약 한도','최대 $'+format96(cap[1])+' · 잔여액 미확인')
 }
 const kind=/additional accelerated purchase/i.test(s)?'추가 가속 매각':/accelerated purchase/i.test(s)?(/extended purchase/i.test(s)?'가속·연장 매각':'가속 매각'):/regular purchase/i.test(s)?'일반 매각':/second put notice/i.test(s)?'두 번째 매각 요청':/first put notice/i.test(s)?'첫 번째 매각 요청':'계약상 매각 조건'
 const basis=/VWAP|volume[ -]weighted/i.test(s)?'거래량 가중평균가':/closing (?:sale )?price/i.test(s)?'종가':/market price/i.test(s)?'시장가':'거래가'
 const rates=[...s.matchAll(/(?<![\d.-])(\d{1,3}(?:\.\d+)?)\s*%/g)]
 const context=direct||/as defined in the Facility|regular purchase|accelerated purchase|put notice|advance notice|Yorkville|White Lion/i.test(s)
 if(!context||!rates.length)return out
 const risk=/beneficial owner|outstanding shares|trading volume|exchange cap|ownership limitation|commitment fee|penalty|reserve[d]? (?:from|for)|voting power|interest rate/i.test(s)
 if(risk)return out
 const values=new Set(rates.map(m=>Number(m[1])))
 const floor=/floor price|price floor|minimum price threshold/i.test(s)
 const price=/purchase price|advance price|price per share|price for (?:each|the) (?:ELOC )?shares/i.test(s)
 const ratio=price&&/purchase price|advance price|price per share|price for/i.test(s.slice(0,rates[0].index))&&rates.every(m=>/^\s*of (?:the )?(?:lower|lesser|lowest|average|market price|VWAP|daily VWAP|closing|volume[ -]weighted|dollar volume[ -]weighted|purchase date VWAP|trading price)/i.test(s.slice(m.index+m[0].length)))
 const explicit=!/fee|commission|penalty|interest|premium/i.test(s)&&rates.length===1&&/(?:\d% discount (?:to|from|off)|discount of \d+(?:\.\d+)?% (?:to|from|off))/i.test(s)
 if(!price&&!explicit&&!floor)return out
 if(values.size!==1||!ratio&&!explicit||/floor price (?:equal to|is|of|shall be)|minimum floor|up to \d+(?:\.\d+)?%|at least \d+(?:\.\d+)?%|between \d+%/i.test(s)){
  put('조건 확인',floor?'최저 가격 조건 · 할인율 별도 확인':'복수 비율 또는 조건부 산식 · 원문 확인',kind);return out
 }
 const pct=[...values][0]
 if(pct<=0||pct>100)return out
 const discount=explicit?pct:+(100-pct).toFixed(6)
 const formula=s.slice(rates[0].index).split(/, (?:subject to|provided that|in an amount)|; \(ii\)/i)[0]
 const bases=[/VWAP|volume[ -]weighted/i.test(formula)?'VWAP':'',/lowest (?:traded|sale) price/i.test(formula)?'최저 거래가':'',/closing bid price/i.test(formula)?'마감 매수호가':/closing (?:sale )?price/i.test(formula)?'종가':''].filter(Boolean)
 const base=/lesser of|lower of/i.test(s)?(bases.length>=2?bases.join('·'):'여러 가격')+' 중 낮은 값':basis
 const notes=[floor?'최저 가격 조건 있음':'',/may be reduced|may be adjusted/i.test(s)?'비율 변경 가능':''].filter(Boolean)
 put('할인율',discount+'% 할인 · 기준가의 '+(+(100-discount).toFixed(6))+'%',kind+' · '+base+(notes.length?' · '+notes.join(' · '):''))
 return out
}
const mark98=/(?<!non[- ])\bconvertible (?:[a-z-]+ ){0,5}(?:notes?|debentures?|bonds?|debt)\b/i
function parse98(s){
 const out=[]
 for(const part of s.split(/;\s*●|•/)){
  if(!mark98.test(part)&&!/\b(?:notes?|debentures?|bonds?)\b/i.test(part))continue
  if(/possible profit|can never be greater|preferred|ELOC|equity line|warrants?|as low as|hypothetical|illustrative|would have|for example|stated value/i.test(part))continue
  const add=(type,value,stock)=>out.push({s,type,value,stock})
  const conditional=/until|thereafter|lower of|lesser of|greater of|higher of|event of default|subject to|variable|alternate/i.test(part)
  const until=part.match(/until ([A-Za-z]+) (\d{1,2}), (20\d{2})/i)
  const month=until&&'jan feb mar apr may jun jul aug sep oct nov dec'.split(' ').indexOf(until[1].slice(0,3).toLowerCase())+1
  const tag=month?until[3]+'.'+month+'.'+Number(until[2])+'까지 · 변경 가능':/initial conversion price/i.test(part)?'최초 조건':conditional?'조건에 따라 변경 가능':/converted\b/i.test(part)?'과거 전환 내역':/was adjusted/i.test(part)?'과거 조정 내역':'공시 당시'
  const m=part.match(/(?<!minimum |floor )\bconversion price[”"]? (?:of|at|is|shall be|equal to|was adjusted to|will be|means) (?:US)?(\$(?:\d+)?(?:\.\d+)?)(?![\d.,]\d|[\w%]|\s*(?:million|billion|thousand))/i)
  if(m&&Number(m[1].slice(1))>0)add('전환가격',m[1],tag)
  if(!/\bconversion (?:price|discount|floor)|convertible into|convertible at/i.test(part))continue
  const floor=part.match(/\b(?:floor (?:conversion )?price|minimum conversion price|conversion floor)[”"]? (?:of|at|is|shall be|equal to) (?:US)?(\$\d+(?:\.\d+)?)(?![\d.,]\d|[\w%]|\s*million)|(\$\d+(?:\.\d+)?)\s*\((?:the )?[“"]?Floor Price[”"]?\)/i)
  if(floor&&!/no floor|no minimum|without a floor|eliminat|remov|waiv/i.test(part)&&Number((floor[1]||floor[2]).slice(1))>0)add('최저 전환가격',floor[1]||floor[2],tag)
  const clause=part.slice(part.search(/\bconversion (?:price|discount)|convertible into|convertible at/i))
  if(/purchase price|original issue discount|exercise price|redemption price/i.test(clause))continue
  const ratio=clause.match(/\b(\d+(?:\.\d+)?)%\s+(of|discount to|discount from) (?:the )?((?:lowest |average |daily |closing |bid |market |trading |last |reported |sale |weighted )*(?:VWAP|volume.weighted average price|price))\b/i)
  const direct=clause.match(/^conversion discount (?:of|is|shall be) (\d+(?:\.\d+)?)%/i)
  const pct=ratio?.[2].toLowerCase()==='of'?100-Number(ratio[1]):Number(ratio?.[1]||direct?.[1])
  if(pct>0&&pct<100){
   const basis=ratio?(/lowest/i.test(ratio[3])?'최저 ':'')+(/VWAP|volume/i.test(ratio[3])?'거래량 가중 평균가':'계약 기준가'):'계약 기준가'
   add('할인율',Number(pct.toFixed(6))+'%',basis+' 대비'+(/lower of|lesser of/i.test(part)?' · 두 가격 중 낮은 쪽 적용':/greater of|higher of/i.test(part)?' · 두 가격 중 높은 쪽 적용':conditional?' · 조건부':''))
  }
 }
 return out
}

// Read only evidence available at release time. Never persist grades in news state.
function risks109(facts){
 const groups=new Map()
 for(const pair of facts){
  if(!Array.isArray(pair)||!String(pair[0]).endsWith('원문')||typeof pair[1]!=='string')continue
  const q=pair[1]
  if(/table of contents|trading symbol|automated teller|priced at.the.market/i.test(q))continue
  const keys=[]
  if(mark96.test(q))keys.push('ATM')
  if(mark97.test(q))keys.push('ELOC')
  if(/\bwarrants?\b/i.test(q)&&/exercise|exercisable|purchase|expired|terminated|outstanding|warrant shares|pre.funded/i.test(q))keys.push('워런트')
  if(mark98.test(q)||/\bconversion price\b|convertible preferred stock/i.test(q))keys.push('전환증권')
  for(const key of keys){
   const info=(level,why,stop=false)=>({key,level,why,stop})
   let s=info(1,'현재 조건·잔량 미확인')
   if(/suspend|suspension|terminat|expir|cancel|no longer|fully exercised|exercised in full|redeemed in full|fully repaid|not entered|no outstanding|no remaining|no shares remain|not available|prohibit|waiv|without (?:an? )?obligation/i.test(q)){
    s=info(1,'종료·제한 등 상태 확인 필요',true)
   }else if(keys.length===1&&!/no (?:sales|shares|remaining)|did not|has not|\b(?:not|never|would|assuming|hypothetical|previously|unless|if|illustrative|proposed)\b|subject to approval/i.test(q)){
    const rows=key==='ATM'?parse96(q):key==='ELOC'?parse97(q):key==='전환증권'?parse98(q):[]
    const rem=rows.find(r=>r.type==='잔여 한도')
    const discount=rows.find(r=>r.type==='할인율')
    if(discount&&parseFloat(discount.value)>0&&parseFloat(discount.value)<100&&/\b(?:VWAP|volume.weighted average price)\b/i.test(q)){
     s=info(3,'주가 연동 할인 '+discount.value.split('%')[0]+'% · 주가 하락 시 주식 수 증가 가능')
    }else if(rem){
     s=Number(rem.value.match(/\$([\d,.]+)/)?.[1]?.replaceAll(',',''))>0?info(2,'공시상 남은 매각 한도 '+rem.value):info(1,'잔여 한도 재확인 필요',true)
    }else if(key==='ATM'&&/sales under|entered into|has sold|sold .{0,40}shares/i.test(q))s=info(2,'시장 매각 계약·이력 언급 · 잔여 한도 미확인')
    else if(key==='ELOC'&&/entered into|issue and sell|purchases are subject/i.test(q))s=info(2,'계약 투자자에게 주식 매각 가능 · 잔여 한도 미확인')
    else if(key==='워런트'&&/full ratchet/i.test(q)&&/resets? the exercise price/i.test(q))s=info(2,'저가 발행 시 행사가 하향 가능')
   }
   const old=groups.get(key)
   if(!old||s.stop||!old.stop&&s.level>old.level)groups.set(key,s)
  }
 }
 return [...groups.values()]
}
function compare112(x,level){
 if(x.tag!=='호재 후보')return null
 const risk=['미확인','확인 필요','주의','높음'][level]||'미확인'
 let strength='판단 보류',reason='발표 내용과 적용 범위를 원문에서 확인하세요.'
 const d=x.deal
 if(x.symbols.length!==1)reason='여러 종목이 있어 회사별 영향을 나누기 어려워요.'
 else if(x.prior?.label==='반복 보도 가능성')reason='비슷한 보도가 있어 새로 바뀐 내용을 먼저 확인하세요.'
 else if(x.topic==='FDA 승인'){
  strength='강함';reason='미국 식품의약국 승인 발표예요. 승인 대상과 판매 범위를 확인하세요.'
 }else if(x.topic==='임상 결과'){
  strength='중간';reason='임상 주요 목표 달성 발표예요. 판매 승인까지는 추가 확인이 필요해요.'
 }else if(x.topic==='계약·수주'){
  reason='확정 주문액과 연매출을 비교하기 어려워요.'
  if(!d?.conditional&&!d?.long&&[1,2,3].includes(d?.tier)&&Number.isFinite(d.amount)&&d.amount>0&&Number.isFinite(d.revenue)&&d.revenue>0&&!(d.floor&&d.tier===1)){
   strength=['','제한적','중간','강함'][d.tier]
   reason='발표 금액이 연매출의 '+(d.floor?'최소 ':'')+(d.tier===3?'30% 이상':d.tier===2?(d.floor?'10% 이상':'10% 이상 30% 미만'):'10% 미만')+'이에요.'
  }
 }
 const conflict=level>=2&&strength==='강함'
 const caution=conflict?'새 주식이 얼마나 나올 수 있는지 확인하세요.':!level?'희석 위험을 판단할 자료가 부족해요.':''
 return {strength,conflict,title:'호재 강도 '+strength+' · 희석 '+risk,reason:reason+(caution?' '+caution:'')}
}
export function lines109(x,db,now,record){
 if(x.symbols.length!==1)return ['희석 등급 보류 · 여러 종목 포함']
 const id=db?.ids.get(x.symbols[0])
 if(!id||!Number.isFinite(db.checked)||db.checked>now+300||now-db.checked>86400)return ['희석 미확인 · 종목 또는 공시 자료 확인 필요']
 const latest=new Map()
 const day=new Intl.DateTimeFormat('sv-SE',{timeZone:'America/New_York'}).format(x.ts*1000)
 for(const r of db.index.get(id)||[]){
  if(r.time>x.ts||x.ts-r.time>30*86400||r.date>day||Date.parse(r.date)<Date.parse(day)-30*86400000)continue
  for(const s of r.signals){
   const prev=latest.get(s.key)
   if(!prev||r.date>prev.date||r.date===prev.date&&(s.stop||!prev.stop&&s.level>prev.level))
    latest.set(s.key,{...s,date:r.date,url:r.url})
  }
 }
 const rows=[...latest.values()].sort((a,b)=>b.level-a.level||b.date.localeCompare(a.date))
 if(!rows.length)return ['희석 미확인 · 발표 전 30일 공시에서 판단 근거 부족']
 const top=rows[0]
 record?.(top.level,top)
 return [['','🔎 희석 확인 필요','🟠 희석 주의','🔴 희석 위험 높음'][top.level]+' · 발표 전 30일 공시 기준',
 ...rows.map(r=>r.date+' '+r.key+' · '+r.why),'실제 추가 발행 여부는 별도 확인',top.url]
}
export function message(x,db,now=Math.floor(Date.now()/1000),flow=[]){
 const stamp=new Date(x.ts*1000+32400000).toISOString().slice(5,16).replace('T',' ')
 const dot={'호재 후보':'🟢','악재 후보':'🔴'}[x.tag]||'⚪'
 let level=0
 const risk=lines109(x,db,now,n=>{level=n})
 const pair=compare112(x,level)
 const comparison=pair?[pair.title+' (발표 전 30일 기준)',pair.reason]:[]
 const refs=x.sec?.filter(r=>!risk.includes(r.url)||r.labels.includes('주식 발행·매각'))
 const body=[dot+' [뉴스'+(x.priority?' · '+x.priority:'')+'] '+x.symbols.join(' · ')+' | '+x.tag,(x.topic?x.topic+' · ':'')+x.summary,...comparison,...[x.deal?.note,x.deal?.detail].filter(Boolean),...risk,...flow,x.title.replace(/[@\u0000-\u001f]/g,' '),x.source+' · '+stamp+' 한국시간',x.url,...priorLines106(x.prior),...(refs?.length?['⚠️ 이전 공시 언급 · 현재 잔량·계약 상태 미확인',...refs.map(r=>r.symbol+' '+r.date+' '+r.labels.join(' · ')),...(!risk.includes(refs[0].url)?[refs[0].url]:[])]:x.sec===null&&x.symbols.length>1?['공시 대조 불가']:[])].join('\n')
 if(body.length<=4000)return body
 return body.slice(0,3800).replace(/[\uD800-\uDBFF]$/,'')+'\n… 긴 알림 일부 생략'
}
export function freeze115(book,items,db,now){
 const rows=book.rows.filter(r=>r.ts>=now-90*86400)
 for(const x of items){
  if(x.tag!=='호재 후보'||x.symbols.length!==1||x.prior?.label==='반복 보도 가능성'||!['계약·수주','FDA 승인','임상 결과'].includes(x.topic)||!Number.isSafeInteger(x.ts)||x.ts>now||x.ts<now-90*86400)continue
  const symbol=x.symbols[0]
  if(rows.some(r=>r.url===x.url&&r.ts===x.ts&&r.symbol===symbol))continue
  const r={ts:x.ts,url:x.url,symbol,captured:now,...book.read(x)}
  const id=db?.ids.get(symbol)
  if(id&&(!r.cik||r.cik===id)&&db.checked<=now){
   const before=(db.index.get(id)||[]).filter(f=>f.time<x.ts)
   lines109(x,{...db,index:new Map([[id,before]])},now,(level,t)=>{
    r.risk={level,key:t.key,why:t.why,url:t.url,date:t.date}
   })
  }
  rows.push(r)
 }
 return rows
}
async function main(){
 const ua=process.env.SEC_USER_AGENT
 delete process.env.SEC_USER_AGENT
 const token=process.env.TELEGRAM_BOT_TOKEN
 delete process.env.TELEGRAM_BOT_TOKEN
 const file='news.json',historyFile='headlines106.json'
 let archive=existsSync(historyFile)?JSON.parse(readFileSync(historyFile,'utf8')):[]
 const state=existsSync(file)?JSON.parse(execFileSync('python3',[dir+'news.py','recheck',file],{env:{PATH:process.env.PATH},maxBuffer:4000000})): {start:Math.floor(Date.now()/1000),sources:{},rows:[]}
 const git=(...args)=>execFileSync('git',args,{stdio:'pipe'})
 let ledger,dirty=false
 const privateFile='conditions115.enc',siteFile='conditions115.json'
 function save(){
  writeFileSync(file,JSON.stringify(state)+'\n')
  writeFileSync(historyFile,JSON.stringify(archive)+'\n')
  const extra=dirty?[privateFile,siteFile]:[]
  git('add','--',file,historyFile,...extra)
  if(!git('diff','--cached','--name-only','--',file,historyFile,...extra).length)return
  git('-c','user.name=github-actions[bot]','-c','user.email=41898282+github-actions[bot]@users.noreply.github.com','commit','-m','News checkpoint [skip ci]','--',file,historyFile,...extra)
  git('push','origin','HEAD:refs/heads/radar-news-102')
  dirty=false
 }
 let id
 try{id=unlock(token,JSON.parse(readFileSync('../paired/monitor/telegram.json')).box)}catch{}
 console.log('NEWS102 paired',!!id)
 state.deliveryReady=!!id
 let db
 try{db=index104(JSON.parse(readFileSync('../paired/monitor/feed.json')),readFileSync('../universe/v3/monitor.tsv','utf8'))}catch{console.log('::warning::SEC comparison unavailable')}
 let snapshot,format
 if(id&&db)try{
  const mod=(await import('../v3/market80.cjs')).default
  snapshot=mod.snapshot111(token,id,'../alerts80.enc',JSON.parse(readFileSync('../paired/monitor/feed.json')))
  format=mod.flow111
  console.log('NEWS111 private snapshot connected')
 }catch{console.log('::warning::Private market snapshot unavailable')}
 if(id&&db)try{
  const mod=(await import('../v3/market80.cjs')).default
  if(existsSync(siteFile)&&!existsSync(privateFile))throw Error()
  ledger=mod.ledger115(token,id,JSON.parse(readFileSync('../paired/monitor/feed.json')),['../alerts80.enc','../previous115.enc'],existsSync(privateFile)?readFileSync(privateFile,'utf8'):null)
 }catch{console.log('::warning::Historical conditions unavailable')}
 function update115(items,now,first){
  if(ledger)try{
   const next=freeze115(ledger,items,db,now)
   if(!existsSync(privateFile)||JSON.stringify(next)!==JSON.stringify(ledger.rows)){
    const packet=ledger.pack(next)
    writeFileSync(privateFile,packet.state)
    writeFileSync(siteFile,JSON.stringify(packet.site))
    dirty=true
    ledger.rows=next
   }
   if(first||dirty)console.log('NEWS115 saved cases',next.length)
  }catch{console.log('::warning::Could not record historical conditions')}
 }
 const start=Date.now()
 if(!active(start)&&existsSync(file)){
  update115(JSON.parse(readFileSync(file,'utf8')).rows,Math.floor(start/1000),true)
  if(dirty){
   git('add','--',privateFile,siteFile)
   git('-c','user.name=github-actions[bot]','-c','user.email=41898282+github-actions[bot]@users.noreply.github.com','commit','-m','Historical conditions checkpoint [skip ci]','--',privateFile,siteFile)
   git('push','origin','HEAD:refs/heads/radar-news-102')
  }
 }

 let success=false,deliveryFailed=false
 for(let i=0;i<5;i++){
  await sleep(Math.max(0,start+i*60000-Date.now()))
  if(!active(Date.now()))break
  const skip=paused(state,Math.floor(Date.now()/1000))
  let feeds=[]
  try{
   feeds=JSON.parse(execFileSync('python3',[dir+'news.py','../universe/v3/monitor.tsv',...skip],{env:{PATH:process.env.PATH},timeout:40000,maxBuffer:4000000}))
  }catch{console.log('::warning::News collection timed out or parser failed')}
  if(skip.length)console.log('NEWS102 cooling down',skip)
  if(!active(Date.now()))break
  const changed=feeds.some(f=>f.name==='Business Wire'||Boolean(f.count)!==Boolean(state.sources[f.name]?.count))
  const now=Math.floor(Date.now()/1000),previous=state.rows.map(x=>x.key).join()
  merge(state,feeds,now)
  for(const row of state.rows)row.sec=link104(row,db,now)
  archive=compare106(state.rows,archive,now)
  state.comparison106={count:archive.length,oldest:archive.at(-1)?.ts}
  await enrich105(state.rows,db,now,ua)
  update115(state.rows,now,i===0)
  console.log('NEWS102',feeds.map(x=>[x.name,x.count,x.rows.length,x.error||x.format]))
  success ||= feeds.some(x=>x.count)
  if(dirty||changed||i===0||i===4||previous!==state.rows.map(x=>x.key).join())save()
  if(!id||deliveryFailed)continue
  let market
  try{market=snapshot?.(Date.now())}catch{console.log('::warning::Market comparison unavailable')}
  for(const x of state.rows.filter(x=>x.alert==='pending').reverse().slice(0,8)){
   if(!active(Date.now()))break
   try{
   const res=await fetch('https://api.telegram.org/bot'+token+'/sendMessage',{method:'POST',redirect:'error',headers:{'Content-Type':'application/json'},body:JSON.stringify({chat_id:id,text:message(x,db,now,x.tag!=='호재 후보'?[]:market&&format?format(x,market):['수급 자료 미확인']),link_preview_options:{is_disabled:true}}),signal:AbortSignal.timeout(12000)})
   const b=await res.json()
   if(!res.ok||!b.ok||b.result?.chat?.id!==id)throw Error()
   }catch{
    deliveryFailed=true
    state.deliveryReady=false
    save()
    console.log('::warning::News delivery pending, retry on next run')
    break
   }
   x.alert='sent';save();await sleep(1200)
  }
 }
 for(const [name,src] of Object.entries(state.sources)){
  if(src.error)console.log('::warning::'+name+' unavailable ('+src.error+'), last successful check '+(src.lastOK||'none'))
 }
 if(!id||deliveryFailed||active(start)&&!success)process.exitCode=1
}
if(process.argv[1]===fileURLToPath(import.meta.url))main().catch(()=>{console.error('NEWS102 checkpoint, fetch or delivery failed');process.exitCode=1})
