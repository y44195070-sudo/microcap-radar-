import {createHash,createCipheriv,createDecipheriv,randomBytes} from 'node:crypto'
import {existsSync,readFileSync,writeFileSync} from 'node:fs'
import {execFileSync} from 'node:child_process'
import {pathToFileURL} from 'node:url'
import {setTimeout as sleep} from 'node:timers/promises'
const site='https://microcap-radar-v3-jw37.intentpearl12.chatgpt.site/'
const types={issued57:'보통주 발행 내역 · 시점 확인 필요',facility57:'ATM·ELOC 문구 · 집행 미확인',resale57:'재매각 문구 · 발행 미확인',register57:'증권 등록 · 발행 미확인',prospect57:'투자설명서 · 결제 미확인',terms57:'희석 조건 확인 필요',award:'⚪ 주식·권리 부여',tax:'⚪ 세금 관련 매도',purchase:'🟢 주식 매수 보고',planbuy:'⚪ 사전 계획 매수',plansec:'⚪ 사전 계획 매도',sale:'🔴 주식 매도 보고',deal:'🟠 주식 인수 계약',notice:'⚪ 매각 예정 신고 · 체결 미확인',initial:'⚪ 최초 보유 보고',gift:'⚪ 증여',withheld:'⚪ 정산',exit:'🔴 지분 축소 · 5% 초과 지위 종료',stake:'대량 보유 변경 · 미판정',mixed:'복합 거래 · 미판정',other:'기타 거래 · 미판정'}
const fallback={'8-K':'주요 사항','6-K':'외국 발행사 보고','424B5':'추가 투자설명서','S-1':'증권 등록서','S-3':'증권 등록서','F-1':'증권 등록서','F-3':'증권 등록서','424B3':'투자설명서','EFFECT':'등록 효력 통지'}
function check(ok){if(!ok)throw Error('invalid input')}
export function pairing(updates,code,now){
 check(/^[a-zA-Z0-9_-]{12,64}$/.test(code))
 const ids=new Set()
 for(const {message:m} of updates){
  if(m?.chat?.type==='private'&&Number.isSafeInteger(m.chat.id)&&m.chat.id>0&&m.from?.id===m.chat.id&&!m.from.is_bot&&!m.forward_origin&&m.text==='/start '+code&&m.date*1000>=now-86400000&&m.date*1000<=now+60000)ids.add(m.chat.id)
 }
 check(ids.size<=1)
 return [...ids][0]
}
export function lock(token,id){
 const iv=randomBytes(12),key=createHash('sha256').update(token).digest()
 const c=createCipheriv('aes-256-gcm',key,iv)
 return Buffer.concat([iv,c.update(String(id)),c.final(),c.getAuthTag()]).toString('base64')
}
export function unlock(token,box){
 const buf=Buffer.from(box,'base64')
 const c=createDecipheriv('aes-256-gcm',createHash('sha256').update(token).digest(),buf.subarray(0,12))
 c.setAuthTag(buf.subarray(-16))
 const id=Number(Buffer.concat([c.update(buf.subarray(12,-16)),c.final()]).toString())
 check(Number.isSafeInteger(id)&&id>0)
 return id
}
export function batches(feed,state){
 check(feed.version===1&&feed.summary.stored===Object.keys(feed.rows).length&&Number.isFinite(state.start))
 const sent=new Set(state.sent),out=[]
 for(const [a,r] of Object.entries(feed.rows).sort((a,b)=>Date.parse(a[1].first_seen)-Date.parse(b[1].first_seen))){
  if(r.stage!=='pending_analysis'||sent.has(a)||Date.parse(r.first_seen)<=state.start)continue
  check(/^\d{10}-\d\d-\d{6}$/.test(a)&&Number.isSafeInteger(r.cik)&&/^[A-Z0-9.-]+$/.test(r.symbols[0])&&/^[A-Z0-9 /.-]{1,32}$/.test(r.form))
  const url='https://www.sec.gov/Archives/edgar/data/'+r.cik+'/'+a.replaceAll('-','')+'/'+a+'-index.htm'
  check(url===r.url)
  const kst=new Date(Date.parse(r.updated)+32400000).toISOString().slice(5,16).replace('T',' ')
  const info=r.analysis
  const colors={호재:'🟢 호재',악재:'🔴 악재',중립:'⚪ 중립',혼재:'🟠 혼재',유보:'⚪ 판단 보류'}
  const news=info?.kind==='news59'&&info.form===r.form&&info.cik===r.cik&&r.filed&&info.filed===r.filed&&Object.hasOwn(colors,info.signal)&&typeof info.title==='string'&&/^[^@:\x00-\x1f]{1,90}$/u.test(info.title)&&!/[a-z0-9]\.[a-z]/i.test(info.title)
  const tag=news?colors[info.signal]+' · '+info.title:info&&info.form===r.form&&info.cik===r.cik&&Object.hasOwn(types,info.kind)?types[info.kind]:((fallback[r.form.split('/')[0]]||'신규 공시')+' · 분석 대기')
  const detail=info?.form===r.form&&info.cik===r.cik&&Object.hasOwn(types,info.kind)&&info.kind.endsWith('57')&&Array.isArray(info.facts)?info.facts.find(x=>Array.isArray(x)&&['발행 언급량','본문 키워드'].includes(x[0]))?.[1]:null
  const suffix=typeof detail==='string'&&/^[가-힣A-Z0-9, ·]{1,100}$/.test(detail)?' · '+detail:''
  const line=r.symbols[0]+' · '+r.form+' · '+kst+' KST\n' +tag+suffix+'\n'+url
  let b=out.at(-1)
  if(!b||b.ids.length>=10||b.text.length+line.length>3600){
   b={ids:[],text:'📡 Microcap Radar V3 · 신규 공시\n'+site}
   out.push(b)
  }
  b.ids.push(a);b.text+='\n\n'+line
 }
 return out
}
export async function drain(feed,state,send,save,pause=sleep){
 const all=batches(feed,state)
 const count=all.reduce((n,b)=>n+b.ids.length,0)
 console.log('Pending filings:',count,'batches:',all.length)
 for(const b of all){
  await send(b.text)
  state.sent.push(...b.ids)
  await save(state)
  await pause(1200)
 }
 check(batches(feed,state).length===0)
 console.log('Telegram batches delivered:',all.length,'filings:',count,'remaining: 0')
}
let phase='configuration'
async function main(){
 const token=process.env.TELEGRAM_BOT_TOKEN,code=process.env.TELEGRAM_PAIR_CODE
 delete process.env.TELEGRAM_BOT_TOKEN
 delete process.env.TELEGRAM_PAIR_CODE
 if(!token){console.log('Telegram not configured');return}
 check(/^\d+:[A-Za-z0-9_-]+$/.test(token))
 const method=async(name,body)=>{
  phase=name
  const res=await fetch('https://api.telegram.org/bot'+token+'/'+name,{method:'POST',redirect:'error',headers:{'Content-Type':'application/json'},body:JSON.stringify(body),signal:AbortSignal.timeout(18000)})
  phase=name+' HTTP '+res.status
  const msg=await res.json()
  check(res.ok&&msg.ok)
  return msg.result
 }
 const file='monitor/telegram.json'
 const git=(...args)=>execFileSync('git',args,{stdio:'pipe'})
 function save(state){
  phase='checkpoint write'
  writeFileSync(file,JSON.stringify(state)+'\n')
  git('add','--',file)
  git('-c','user.name=github-actions[bot]','-c','user.email=41898282+github-actions[bot]@users.noreply.github.com','commit','-m','Radar delivery checkpoint [skip ci]','--',file)
  phase='checkpoint push'
  git('push','origin','HEAD:refs/heads/radar-v3-monitor-state')
 }
 let state=existsSync(file)?JSON.parse(readFileSync(file)):null
 if(!state){
  if(!code){console.log('Pairing code required');return}
  const updates=await method('getUpdates',{limit:100,timeout:0,allowed_updates:['message']})
  const id=pairing(updates,code,Date.now())
  if(!id){console.log('Awaiting private pairing');return}
  state={box:lock(token,id),start:Date.now(),sent:[],welcome:false}
  save(state)
 }
 phase='paired account'
 const id=unlock(token,state.box)
 async function send(text){
  const result=await method('sendMessage',{chat_id:id,text,link_preview_options:{is_disabled:true}})
  check(result.chat.id===id&&result.message_id>0)
 }
 if(!state.welcome){
  await send('✅ Microcap Radar V3 연결 완료\n연결 이후 새로 감지된 공시를 모아서 보냅니다.\n'+site)
  state.welcome=true
  save(state)
  await sleep(1200)
 }
 phase='render'
 await drain(JSON.parse(readFileSync('monitor/feed.json')),state,send,save)

}
if(process.argv[1]&&import.meta.url===pathToFileURL(process.argv[1]).href){
 main().catch(()=>{console.error('Telegram step failed at '+phase);process.exitCode=1})
}
