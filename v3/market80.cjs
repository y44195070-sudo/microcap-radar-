const fs=require('node:fs'),crypto=require('node:crypto')
const pub='MIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8AMIIBCgKCAQEAxQK4wFfvAcTEEFp8sDVnP1OZkMuq+1VqaRcmcEUaSTgMPWcizdVBp7J2xjEJZMlq11GOkzcyyfg6nPQsTs6zsZMEdEb2BrmtGZtRggm3Lhzdh9V0J8J0rsC/2zyYosUWZdtMVkBBhUWwdkXlqHgKpbK9wZTSfn9AbuEDLuSTZ+mKFGO+8AKzwye+YN6gRQ1DypU0mVWo5jZjIuv6U8hxDPGLqP2qpkKaHq8JCfoIDleiBvefiUdCESJi7yIgYtxq5tWADyPbY24Ml3QA3rNBF4tmkTWP9mTBnxFRs5kK97rlSDRFAacznE1SQ8j6IyPO6pxFCz7yWssu4FZjXdXsiwIDAQAB'
const now=new Date(), day=ms=>new Date(ms).toISOString().slice(0,10)
const symbolMap=new Map()
for(const row of fs.readFileSync(__dirname+'/monitor.tsv','utf8').trim().split('\n')){
 const [id,tickers]=row.split('\t')
 for(const t of tickers.split(','))if(/^[A-Z]{1,5}$/.test(t))symbolMap.set(t,symbolMap.has(t)?null:+id)
}
function save(name,date,rows){
 if(rows.length<100)throw Error('coverage')
 const data=Buffer.from(JSON.stringify({version:1,checked:now.toISOString(),date,rows}))
 const key=crypto.randomBytes(32),iv=crypto.randomBytes(12)
 const cipher=crypto.createCipheriv('aes-256-gcm',key,iv)
 const body=Buffer.concat([cipher.update(data),cipher.final(),cipher.getAuthTag()])
 const wrapped=crypto.publicEncrypt({key:Buffer.from(pub,'base64'),format:'der',type:'spki',oaepHash:'sha256',padding:crypto.constants.RSA_PKCS1_OAEP_PADDING},key)
 fs.writeFileSync('out/'+name+'.json',JSON.stringify([wrapped,iv,body].map(b=>b.toString('base64'))))
 fs.writeFileSync('out/'+name+'.local',data,{mode:0o600})
 console.log(name,rows.length,date)
}
function box115(obj){
 const data=Buffer.from(JSON.stringify(obj))
 const key=crypto.randomBytes(32),iv=crypto.randomBytes(12)
 const cipher=crypto.createCipheriv('aes-256-gcm',key,iv)
 const body=Buffer.concat([cipher.update(data),cipher.final(),cipher.getAuthTag()])
 const wrapped=crypto.publicEncrypt({key:Buffer.from(pub,'base64'),format:'der',type:'spki',oaepHash:'sha256',padding:crypto.constants.RSA_PKCS1_OAEP_PADDING},key)
 return [wrapped,iv,body].map(b=>b.toString('base64'))

}
async function request(url,headers={}){
 const r=await fetch(url,{headers,redirect:'error',signal:AbortSignal.timeout(35000)})
 if(!r.ok)throw Error('status '+r.status)
 return r
}
async function borrow(){
 const file=await (await request('https://www.interactivebrokers.com/shortstock/usa.txt?v='+now.getTime())).text()
 const lines=file.trim().split(/\r?\n/),stamp=lines.shift().split('|').slice(1,3).join(' ').replaceAll('.','-')
 if(!/^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d$/.test(stamp)||!lines.shift().includes('FEERATE|AVAILABLE')||+lines.pop().split('|')[1]!==lines.length)throw Error('format')
 const unique=new Map()
 for(const line of lines){
  const [s,c,,,,,rate,qty]=line.split('|')
  if(c!=='USD'||!symbolMap.get(s)||!/^\d+(\.\d+)?$/.test(rate)||!/^\d+$/.test(qty))continue
  unique.set(s,unique.has(s)?null:[s,symbolMap.get(s),+rate,+qty])
 }
 save('borrow',stamp,[...unique.values()].filter(Boolean))
}
async function bulk(path){
 const token=process.env.MASSIVE_KEY
 if(!token)throw Error('key absent')
 const endpoint='https://api.massive.com/stocks/'
 let url=endpoint+path,all=[]
 for(let i=0;i<10;i++){
  if(i)await new Promise(r=>setTimeout(r,13500))
  const u=new URL(url)
  if(u.origin!=='https://api.massive.com'||!u.pathname.startsWith('/stocks/'))throw Error('origin')
  const page=await (await request(u,{Authorization:'Bearer '+token})).json()
  if(!Array.isArray(page.results))throw Error('schema')
  all.push(...page.results)
  if(!page.next_url)return all
  url=page.next_url
 }
 throw Error('pages')
}
async function interest(){
 const raw=await bulk('v1/short-interest?limit=50000&sort=settlement_date.desc&settlement_date.gte='+day(now-42*86400000))
 const dates=new Map()
 for(const x of raw){
  if(!symbolMap.get(x.ticker)||!Number.isSafeInteger(x.short_interest)||x.short_interest<0||!/^\d{4}-\d\d-\d\d$/.test(x.settlement_date))continue
  if(!dates.has(x.settlement_date))dates.set(x.settlement_date,new Map())
  const m=dates.get(x.settlement_date)
  m.set(x.ticker,m.has(x.ticker)?null:[x.ticker,symbolMap.get(x.ticker),x.short_interest])
 }
 const date=[...dates.keys()].sort().reverse().find(d=>dates.get(d).size>=500)
 if(!date)throw Error('coverage')
 save('short',date,[...dates.get(date).values()].filter(Boolean))
}
async function floats(){
 const m=new Map()
 for(const x of await bulk('vX/float?limit=5000')){
  if(!symbolMap.get(x.ticker)||!Number.isSafeInteger(x.free_float)||x.free_float<=0||!/^\d{4}-\d\d-\d\d$/.test(x.effective_date)||x.free_float_percent>100)continue
  m.set(x.ticker,m.has(x.ticker)?null:[x.ticker,symbolMap.get(x.ticker),x.free_float,x.effective_date])
 }
 save('float',day(now),[...m.values()].filter(Boolean))
}
async function run(){
 for(const fn of [borrow,interest,floats]){
  if(fn!==borrow&&process.env.DAILY!=='yes')continue
  try{await fn()}catch(e){
   console.error(fn.name,/^(status \d+|coverage|key absent|format|schema|pages)$/.test(e.message)?e.message:'request failed')
   process.exitCode=1
  }
 }
}

// Same comparison rules as Radar V3 site release 81b05ca.
const day78=x=>typeof x==='string'&&/^20\d\d-\d\d-\d\d$/.test(x)&&Number.isFinite(Date.parse(x))
function rows78(data,roster,splits,now,grade){
 const m={}
 for(const key of ['short','float','borrow','previous']){
  const source=data[key],map=m[key]=new Map()
  if(!source||!Array.isArray(source.rows)||!Number.isFinite(Date.parse(source.checked))||Date.parse(source.checked)>now+300000)continue
  for(const a of source.rows){
   if(!Array.isArray(a))continue
   const [s,id,n,other]=a
   if(!/^[A-Z]{1,5}$/.test(s)||!Number.isSafeInteger(id)||!roster[id]?.includes(s)||!Number.isFinite(n)||n<0)continue
   if((key==='borrow'||key==='previous')?(!Number.isSafeInteger(other)||other<0):(!Number.isSafeInteger(n)||(key==='float'&&(!n||!day78(other)))))continue
   map.set(s,map.has(s)?null:a)
  }
 }
 const result=[],sd=day78(data.short?.date)?data.short.date:null
 const time=data.borrow?.date,validTime=/^20\d\d-\d\d-\d\d \d\d:\d\d:\d\d$/.test(time)
 const et=new Intl.DateTimeFormat('sv-SE',{timeZone:'America/New_York',dateStyle:'short',timeStyle:'medium'}).format(now)
 const age=(x,t=now)=>(t-Date.parse(x))/86400000
 const stale=!validTime||!Number.isFinite(Date.parse(time.replace(' ','T')+'Z'))||Math.abs(Date.parse(et.replace(' ','T')+'Z')-Date.parse(time.replace(' ','T')+'Z'))>3600000||Math.abs(age(data.borrow?.checked))>1/24
 const stamp=s=>/^20\d\d-\d\d-\d\d \d\d:\d\d:\d\d$/.test(s)?Date.parse(s.replace(' ','T')+'Z'):NaN
 const gap=stamp(time)-stamp(data.previous?.date)
 const elapsed=Date.parse(data.borrow?.checked)-Date.parse(data.previous?.checked)
 const unavailable=stale||stamp(time)>stamp(et)+60000?'최신 대차 자료 확인 필요':
  !Number.isFinite(gap)||!Number.isFinite(elapsed)?'직전 자료 대기 중':
  gap<=0||elapsed<=0?'새 자료 시각 대기 중':
  gap>1800000||elapsed>1800000?'수집 간격 30분 초과':''
 for(const [k,ss] of Object.entries(roster))for(const symbol of ss){
  if(!/^[A-Z]{1,5}$/.test(symbol))continue
  const cik=+k,f=m.float.get(symbol),b=m.borrow.get(symbol),a=m.short.get(symbol)
  const issues=[],float=f?.[2]??null,fee=b?.[2]??null,qty=b?.[3]??null,fd=f?.[3]
  let si=a&&float&&sd?a[2]/float*100:null
  if(!f)issues.push('유통량 미확인')
  else if(age(fd)>120||age(fd)<-1||age(data.float.checked)>3)issues.push('유통량 갱신 확인 필요')
  if(!a||!sd)issues.push('공매도 잔고 미확인')
  else if(age(sd)>35||age(sd)<0||age(data.short.checked)>3)issues.push('공매도 자료 지연')
  if(!b||!validTime)issues.push('대차 미확인')
  else if(stale)issues.push('대차 시각 확인 필요 · 1시간 이내 자료만 선별')
  const split=splits.get(cik)
  if(split&&(!split.day||split.day<=et.slice(0,10)&&(!fd||!sd||split.day>=sd||split.day>=fd))){
   issues.push('병합 전후 수량 기준 확인 필요');si=null
  }
  if(si>100){issues.push('계산 비율 100% 초과 · 수량 확인 필요');si=null}
  if(float&&qty>float)issues.push('대차 가능 수량이 유통량 초과')
  const hits=[float!=null&&float<=1e7,si!=null&&si>=20,fee!=null&&fee>=50]
  const prev=m.previous.get(symbol)
  const reason=unavailable||(!b?'현재 자료 없음':!prev?'직전 종목 자료 없음':
    split&&(!split.day||split.day===et.slice(0,10)||split.day===data.previous.date.slice(0,10))?'병합 기준 확인 필요':
    float&&(qty>float||prev[3]>float)?'수량 기준 확인 필요':'')
  const change=reason?{reason}:changes79(prev,fee,qty)
  result.push({change,live:true,symbol,cik,float,si,fee,qty,hits,issues,grade:grade({cik,symbol}),fd,sd,short:a?.[2],match:!issues.length&&hits.every(Boolean)})
 }
 return result
}
function changes79(prev,fee,qty){
 const delta=Math.round((fee-prev[2])*10000)/10000,drop=prev[3]-qty
 const surge=delta>=20,drain=drop>=10000&&2*drop>=prev[3]
 return {oldFee:prev[2],oldQty:prev[3],delta,drop,surge,drain,count:Number(surge)+Number(drain)}
}
const reviewed66={
'0001193125-26-503187':['2026-12-23',25],
'0001193125-26-502206':['2026-12-29',16],
'0001493152-26-057300':['2026-12-22',15,4,963],
'0001668438-26-000017':['2026-12-22',6,1,964],
'0001213900-26-130763':['2026-12-22',30,1,966],
'0001193125-26-503276':['2026-12-21',6,1,957],
'0001185185-26-006108':['2026-12-21',25,1,961],
'0001193125-26-503402':['2026-12-21',9],
'0001493152-26-057151':['2026-12-21',11,1,955],
'0001213900-26-130255':['2026-12-14',83],
'0001213900-26-130298':['2026-12-21',2],
'0001493152-26-057141':['2026-12-21',10],
'0001493152-26-057129':['2026-12-21',80,1,951],
'0001104659-26-139124':['2027-01-04',5],
'0001819142-26-000081':['2026-12-29',20],
'0001213900-26-130305':['',10,1,0,'주총 승인'],
'0001493152-26-057142':['',15,1,0,'주총 승인'],
'0001493152-26-056623':['',20,1,0,'주총 승인'],
'0001437749-26-040370':['',0,1,0,'비율 범위 승인'],
'0001178913-26-005772':['',0,1,0,'조건부 상장 유지']
}
function ny66(now=new Date()){
 return new Intl.DateTimeFormat('sv-SE',{timeZone:'America/New_York'}).format(now)
}
function extract66(r){
 const q=(r.auto?.facts||[]).find(x=>x[0]==='근거 원문')?.[1]||''
 if(/propos|subject to|authoriz|cancel|postpon|delay|withdraw|range|\bnot\b|reschedul/i.test(q))return []
 const m=q.match(/\b(\d+)-for-(\d+) reverse (?:share|stock) split\b/i)
 if(!m||+m[1]<1||+m[2]<=+m[1]||!Number.isSafeInteger(+m[2]))return []
 const d=q.match(/(?:begin trad(?:ing|e)|trade|trading) (?:on a )?split-adjusted (?:basis )?(?:will begin |is expected to begin )?(?:at (?:the )?(?:market open|opening of (?:the )?market) )?on (?:[A-Za-z]+day, )?([A-Z][a-z]+ \d{1,2}, 20\d\d)/i)
 if(!d)return []
 const when=new Date(d[1]+' UTC')
 if(!Number.isFinite(+when)||when.getUTCDate()!==Number(d[1].split(' ')[1].replace(',',''))||Math.abs(+when-Date.parse(r.filed))>86400000*90)return []
 return [when.toISOString().slice(0,10),+m[2],+m[1]]
}

const {createHash,createDecipheriv}=crypto
function check(ok){if(!ok)throw Error('invalid')}
function unlock(token,box){
 const buf=Buffer.from(box,'base64')
 const c=createDecipheriv('aes-256-gcm',createHash('sha256').update(token).digest(),buf.subarray(0,12))
 c.setAuthTag(buf.subarray(-16))
 const id=Number(Buffer.concat([c.update(buf.subarray(12,-16)),c.final()]).toString())
 check(Number.isSafeInteger(id)&&id>0)
 return id
}

const {execFileSync}=require('node:child_process')
const roster={}
for(const [s,id] of symbolMap)if(id)(roster[id]??=[]).push(s)
function active(ms){
 const t=new Date(ms+32400000),hour=(t.getUTCDay()+6)%7*24+t.getUTCHours()
 return hour>=10&&hour<130
}
function splitMap(feed){
 const map=new Map([[2018222,{day:'',filed:'20261214'}],[896493,{day:'',filed:'20261214'}],[1558569,{day:'',filed:'20261216'}]])
 for(const [acc,r] of Object.entries(feed.rows)){
  const verified=reviewed66[acc]
  if(!verified&&r.analysis?.category!=='병합')continue
  const id=Number(r.cik),prior=map.get(id)
  if(prior&&(prior.filed>r.filed||prior.filed===r.filed&&!verified?.[0]))continue
  const filed=r.filed.replace(/^(....)(..)(..)$/,'$1-$2-$3')
  const [day='']=verified||extract66({auto:r.analysis,filed})
  map.set(id,{day,filed:r.filed})
 }
 return map
}
function seal(key,state){
 const iv=crypto.randomBytes(12)
 const c=crypto.createCipheriv('aes-256-gcm',key,iv)
 return Buffer.concat([iv,c.update(JSON.stringify(state)),c.final(),c.getAuthTag()]).toString('base64')
}
function openBox(key,data){
 const b=Buffer.from(data,'base64')
 const c=createDecipheriv('aes-256-gcm',key,b.subarray(0,12))
 c.setAuthTag(b.subarray(-16))
 return JSON.parse(Buffer.concat([c.update(b.subarray(12,-16)),c.final()]))
}
function batches(rows,prev,current){
 if(!rows.length)return []
 const header='🔔 대차 변동 · IBKR 미국 동부시간\n'+prev.date+' → '+current.date+'\n'
 const base='https://microcap-radar-v3-jw37.intentpearl12.chatgpt.site/?borrow='
 const result=[]
 let body=''
 for(const {symbol,cik,fee,qty,change:c} of rows){
  let line='\n'+symbol+(c.count===2?' · 두 조건 모두 충족':'')+'\n'
  if(c.surge)line+='대차 수수료 '+c.oldFee+'% → '+fee+'% (+'+c.delta+'%p)\n'
  if(c.drain)line+='빌릴 수 있는 주식 '+c.oldQty.toLocaleString('en-US')+'주 → '+qty.toLocaleString('en-US')+'주\n'
  line+='공시·희석 위험 보기 '+base+symbol+'-'+cik+'\n'
  if(body.length+line.length>3300){result.push(header+body);body=''}
  body+=line
 }
 if(body)result.push(header+body)
 return result
}
async function deliver(state,current,float,feed,send,save,ms,short){
 if(!active(ms))return
 if(short)state.short=short
 state.queue=(state.queue||[]).filter(item=>ms-item.time<=1800000)
 if(!state.borrow||current.date>state.borrow.date){
  const previous=state.borrow
  state.float=float||state.float
  const hits=previous?rows78({borrow:current,previous,float:state.float},roster,splitMap(feed),ms,()=>null)
   .filter(x=>x.change.count).sort((a,b)=>b.change.count-a.change.count):[]
  for(const text of batches(hits,previous,current))state.queue.push({text,time:Date.parse(current.checked)})
  state.borrow=current
  console.log(previous?'alert matches':'alert baseline',hits.length)
  await save(state)
 }else if(float||short){if(float)state.float=float;await save(state)}
 while(state.queue.length){
  await send(state.queue[0].text)
  state.queue.shift()
  await save(state)
  if(state.queue.length)await new Promise(r=>setTimeout(r,1250))
 }
}
async function notify(){
 const token=process.env.TELEGRAM_BOT_TOKEN
 delete process.env.TELEGRAM_BOT_TOKEN
 check(token)
 const git=(...args)=>execFileSync('git',args,{maxBuffer:64*1024*1024,stdio:['ignore','pipe','pipe']})
 const read=name=>JSON.parse(git('show','FETCH_HEAD:monitor/'+name+'.json'))
 const pair=read('telegram')
 check(pair.welcome)
 const id=unlock(token,pair.box)
 const key=createHash('sha256').update('radar-borrow-v80\0'+token+'\0'+id).digest()
 const file='../history/alerts80.enc'
 const state=fs.existsSync(file)?openBox(key,fs.readFileSync(file,'utf8')):{}
 const saveState=data=>{
  fs.writeFileSync(file,seal(key,data))
  const history=(...args)=>git('-C','../history',...args)
  history('add','--','alerts80.enc')
  history('-c','user.name=github-actions[bot]','-c','user.email=41898282+github-actions[bot]@users.noreply.github.com','commit','-m','Radar alert checkpoint [skip ci]','--','alerts80.enc')
  history('push','origin','HEAD:refs/heads/radar-market-78')
 }
 const send=async text=>{
  check(active(Date.now()))
  const r=await fetch('https://api.telegram.org/bot'+token+'/sendMessage',{method:'POST',redirect:'error',
   headers:{'Content-Type':'application/json'},signal:AbortSignal.timeout(18000),
   body:JSON.stringify({chat_id:id,text,link_preview_options:{is_disabled:true}})})
  const j=await r.json()
  check(r.ok&&j.ok&&j.result?.chat?.id===id&&j.result.message_id>0)
  console.log('alert batch accepted')
 }
 const local=name=>JSON.parse(fs.readFileSync('out/'+name+'.local'))
 await deliver(state,local('borrow'),fs.existsSync('out/float.local')?local('float'):null,read('feed'),send,saveState,Date.now(),fs.existsSync('out/short.local')?local('short'):null)
 console.log('alert check complete')
}
// News cards and private alerts share these conditions. No historical backfill.
function screen111(rows,borrowDate){
 const map=new Map()
 for(const r of rows){
  const issue=rx=>r.issues.some(s=>rx.test(s))
  const validFloat=Number.isFinite(r.float)&&!issue(/유통량 갱신|병합/)
  const validSI=validFloat&&Number.isFinite(r.si)&&!issue(/공매도|100% 초과/)
  const validFee=Number.isFinite(r.fee)&&!issue(/대차 시각|대차 미확인/)&&typeof borrowDate==='string'
  const hits=[validFloat&&r.float<=1e7,validSI&&r.si>=20,validFee&&r.fee>=50]
  const count=hits.filter(Boolean).length
  const valid=[validFloat,validSI,validFee].filter(Boolean).length
  const pct=n=>(Math.floor(n*100)/100).toLocaleString('ko-KR',{maximumFractionDigits:2})+'%'
  const lines=[
   '유통주식 '+(validFloat?r.float.toLocaleString('ko-KR')+'주 · '+r.fd:r.float==null?'미확인':'기준일·병합 확인 필요'),
   '공매도 잔고 비율 '+(validSI?pct(r.si)+' · '+r.sd:issue(/공매도 자료 지연/)?'자료 지연':'비교 보류'),
   '연 대차료 '+(validFee?pct(r.fee)+' · '+borrowDate.slice(0,16)+' 미국 동부':r.fee==null?'미확인':'자료 지연')
  ]
  if(validFee&&Number.isSafeInteger(r.qty))lines.push('IBKR 대차 가능 '+r.qty.toLocaleString('ko-KR')+'주')
  const ok=valid===3&&!r.issues.length
  const title=ok?'수급 조건 '+count+'/3 충족':'수급 판정 보류 · '+valid+'개 확인'
  if(issue(/유통량 초과/))lines.push('대차 수량과 유통량 기준 확인 필요')
  map.set(r.symbol,map.has(r.symbol)?null:{title,lines,match:ok&&count===3,cik:r.cik})
 }
 return map
}
function flow111(x,map){
 if(x.tag!=='호재 후보')return []
 if(x.symbols.length!==1)return ['수급 비교 보류 · 여러 종목 포함']
 const entry=map?.get(x.symbols[0])
 return entry?[entry.title,...entry.lines]:['수급 자료 미확인']
}

function snapshot111(token,id,path,feed){
 const key=createHash('sha256').update('radar-borrow-v80\0'+token+'\0'+id).digest()
 const {borrow,short,float}=openBox(key,fs.readFileSync(path,'utf8'))
 const splits=splitMap(feed)
 return ms=>{
 const day78=x=>typeof x==='string'&&/^20\d\d-\d\d-\d\d$/.test(x)&&Number.isFinite(Date.parse(x))&&new Date(x).toISOString().slice(0,10)===x
function rows78(data,roster,splits,now,grade){
 const m={}
 for(const key of ['short','float','borrow','previous']){
  const source=data[key],map=m[key]=new Map()
  if(!source||!Array.isArray(source.rows)||!Number.isFinite(Date.parse(source.checked))||Date.parse(source.checked)>now+300000)continue
  for(const a of source.rows){
   if(!Array.isArray(a))continue
   const [s,id,n,other]=a
   if(!/^[A-Z]{1,5}$/.test(s)||!Number.isSafeInteger(id)||!roster[id]?.includes(s)||!Number.isFinite(n)||n<0)continue
   if((key==='borrow'||key==='previous')?(!Number.isSafeInteger(other)||other<0):(!Number.isSafeInteger(n)||(key==='float'&&(!n||!day78(other)))))continue
   map.set(s,map.has(s)?null:a)
  }
 }
 const result=[],sd=day78(data.short?.date)?data.short.date:null
 const time=data.borrow?.date,validTime=/^20\d\d-\d\d-\d\d \d\d:\d\d:\d\d$/.test(time)
 const et=new Intl.DateTimeFormat('sv-SE',{timeZone:'America/New_York',dateStyle:'short',timeStyle:'medium'}).format(now)
 const age=(x,t=now)=>(t-Date.parse(x))/86400000
 const stamp=s=>/^20\d\d-\d\d-\d\d \d\d:\d\d:\d\d$/.test(s)&&day78(s.slice(0,10))?Date.parse(s.replace(' ','T')+'Z'):NaN
 const lag=stamp(et)-stamp(time)
 const stale=!validTime||!Number.isFinite(lag)||lag < -60000||lag>3600000||Math.abs(age(data.borrow?.checked))>1/24
 const gap=stamp(time)-stamp(data.previous?.date)
 const elapsed=Date.parse(data.borrow?.checked)-Date.parse(data.previous?.checked)
 const unavailable=stale||stamp(time)>stamp(et)+60000?'최신 대차 자료 확인 필요':
  !Number.isFinite(gap)||!Number.isFinite(elapsed)?'직전 자료 대기 중':
  gap<=0||elapsed<=0?'새 자료 시각 대기 중':
  gap>1800000||elapsed>1800000?'수집 간격 30분 초과':''
 for(const [k,ss] of Object.entries(roster))for(const symbol of ss){
  if(!/^[A-Z]{1,5}$/.test(symbol))continue
  const cik=+k,f=m.float.get(symbol),b=m.borrow.get(symbol),a=m.short.get(symbol)
  const issues=[],float=f?.[2]??null,fee=b?.[2]??null,qty=b?.[3]??null,fd=f?.[3]
  let si=a&&float&&sd?a[2]/float*100:null
  if(!f)issues.push('유통량 미확인')
  else if(age(fd)>120||fd>et.slice(0,10)||age(data.float.checked)>3)issues.push('유통량 갱신 확인 필요')
  if(!a||!sd)issues.push('공매도 잔고 미확인')
  else if(age(sd)>35||sd>et.slice(0,10)||age(data.short.checked)>3)issues.push('공매도 자료 지연')
  if(!b||!validTime)issues.push('대차 미확인')
  else if(stale)issues.push('대차 시각 확인 필요 · 1시간 이내 자료만 선별')
  const split=splits.get(cik)
  if(split&&(!split.day||split.day<=et.slice(0,10)&&(!fd||!sd||split.day>=sd||split.day>=fd))){
   issues.push('병합 전후 수량 기준 확인 필요');si=null
  }
  if(si>100){issues.push('계산 비율 100% 초과 · 수량 확인 필요');si=null}
  if(float&&qty>float)issues.push('대차 가능 수량이 유통량 초과')
  const hits=[float!=null&&float<=1e7,si!=null&&si>=20,fee!=null&&fee>=50]
  const prev=m.previous.get(symbol)
  const reason=unavailable||(!b?'현재 자료 없음':!prev?'직전 종목 자료 없음':
    split&&(!split.day||split.day===et.slice(0,10)||split.day===data.previous.date.slice(0,10))?'병합 기준 확인 필요':
    float&&(qty>float||prev[3]>float)?'수량 기준 확인 필요':'')
  const change=reason?{reason}:changes79(prev,fee,qty)
  result.push({change,borrowCurrent:!!b&&!stale,live:true,symbol,cik,float,si,fee,qty,hits,issues,grade:grade({cik,symbol}),fd,sd,short:a?.[2],match:!issues.length&&hits.every(Boolean)})
 }
 return result
}

 return screen111(rows78({borrow,short,float},roster,splits,ms,()=>null),borrow?.date)
 }
}
function capture115(x,samples,feed){
 const ms=x.ts*1000,symbol=x.symbols[0],id=symbolMap.get(symbol)
 if(!id)return {}
 const et=new Intl.DateTimeFormat('sv-SE',{timeZone:'America/New_York',dateStyle:'short',timeStyle:'medium'}).format(ms)
 const data={}
 for(const name of ['float','short','borrow']){
  const src=samples.map(s=>s[name]).filter(s=>s&&Date.parse(s.checked)<ms&&
   (name!=='borrow'||s.date<et)).sort((a,b)=>Date.parse(b.checked)-Date.parse(a.checked))[0]
  if(src)data[name]=src
 }
 const splits=splitMap({rows:Object.fromEntries(Object.entries(feed.rows).filter(([,r])=>+r.cik===id&&Date.parse(r.updated)<ms))})
 const r=rows78(data,{[id]:[symbol]},splits,ms,()=>null)[0]
 if(!r)return {}
 const out={cik:id}
 if(r.float&&r.fd<=et.slice(0,10)&&!r.issues.some(v=>/유통량 갱신|병합/.test(v))){
  out.float=r.float;out.fd=r.fd;out.fc=data.float.checked
  if(Number.isFinite(r.si)&&r.sd<=et.slice(0,10)&&!r.issues.some(v=>/공매도/.test(v))){
   out.si=r.si;out.sd=r.sd;out.sc=data.short.checked
  }
 }
 if(Number.isFinite(r.fee)&&!r.issues.some(v=>/대차/.test(v))){
  out.fee=r.fee;out.bd=data.borrow.date;out.bc=data.borrow.checked
 }
 return out
}
function ledger115(token,id,feed,files,old){
 const key=createHash('sha256').update('radar-news-v115\0'+token+'\0'+id).digest()
 const marketKey=createHash('sha256').update('radar-borrow-v80\0'+token+'\0'+id).digest()
 const samples=[]
 for(const path of files)try{samples.push(openBox(marketKey,fs.readFileSync(path,'utf8')))}catch{}
 const rows=old?openBox(key,old):[]
 if(!Array.isArray(rows))throw Error('history schema')
 return {rows,read:x=>capture115(x,samples,feed),pack:list=>({state:seal(key,list),site:box115({version:1,rows:list})})}
}
module.exports={ledger115,capture115,deliver,seal,openBox,active,snapshot111,flow111}
if(require.main===module)(process.argv[2]==='notify'?notify():run()).catch(()=>{console.error('market task failed');process.exitCode=1})
