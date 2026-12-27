import {unlock} from './telegram.mjs'
import {readFileSync,writeFileSync,existsSync} from 'node:fs'
import {execFileSync} from 'node:child_process'
import {pathToFileURL} from 'node:url'
import {setTimeout as sleep} from 'node:timers/promises'
const day=86400000
const iso=t=>new Date(t).toISOString().slice(0,10)
const ny=t=>new Intl.DateTimeFormat('sv-SE',{timeZone:'America/New_York'}).format(t)
const site='https://microcap-radar-v3-jw37.intentpearl12.chatgpt.site/'
// Keep the same date rules as the site's calendar. Never anchor to filing date.
function date88(s){
 if(!s)return ''
 const d=new Date(s+' UTC')
 if(!Number.isFinite(+d))return ''
 const iso=d.toISOString().slice(0,10)
 return iso===s||d.toLocaleDateString('en-US',{month:'long',day:'numeric',year:'numeric',timeZone:'UTC'}).toLowerCase()===s.toLowerCase()?iso:''
}
function schedule94(raw){
 if(typeof raw!=='string'||raw.length>850||!/\bwarrants?\b/i.test(raw))return
 const s=raw.replace(/\d+ Table of Contents /gi,'').replace(/\s+/g,' ')
 if(/\b(?:proposed|would|could|unless|subject to (?:the )?(?:receipt|approval)|earlier of|later of|not (?:immediately )?exercisable|extended from|amendment to|formerly|previously|expected to|if approved)\b/i.test(s))return
 const date='([A-Za-z]+ \\d{1,2},? 20\\d{2}|20\\d{2}-\\d{2}-\\d{2})'
 function get(pattern){
  const hits=[...s.matchAll(new RegExp(pattern+date+'\\b','ig'))]
  if(hits.length!==1)return ''
  const d=hits[0][1]
  if(/^20/.test(d))return Number.isFinite(Date.parse(d))&&new Date(d).toISOString().slice(0,10)===d?d:''
  return date88(d.replace(/,? (20\d\d)$/,', $1'))
 }
 const issue=get('\\b(?:warrants? (?:originally )?issued on |issuance date: ?|issue date: ?)')
 let start=get('\\b(?:exercisable (?:beginning (?:on )?|commencing (?:on )?|from |on (?:and after )?)|initial exercise date: ?)')
 let end=get('\\b(?:expir(?:e[sd]?|ing) (?:on )?|expiration date: ?|exercisable until )')
 if((s.match(/\bexpir(?:e[sd]?|ing)\b/gi)||[]).length>1||(s.match(/\bexercisable\b/gi)||[]).length>1)return
 const approval=/exercisable (?:upon|following|on and after|after) (?:the )?(?:receipt of )?(?:stockholder|shareholder) approval/i.test(s)
 const immediate=/\b(?:immediately exercisable|exercisable immediately|exercisable upon issuance)\b/i.test(s)
 let a=start?'':approval?'주주 승인 조건':immediate?'즉시 행사 조건':'',b=/\b(?:have no expiration date|will not expire)\b/i.test(s)?'만기 없음':/expire when exercised in full/i.test(s)?'전량 행사 시 종료':''
 if(immediate&&issue&&!start&&!approval){start=issue;a='발행 즉시'}
 function period(prefix){
  const m=s.match(new RegExp(prefix+'(one|two|three|four|five|six|seven|eight|nine|ten|twelve|\\d{1,3})(?: \\(\\d+\\))?( and one-half)? (months?|years?) (?:after|from|following) (?:their |the )?(date of issuance|issuance date|issue date|issuance|closing)\\b','i'))
  if(!m)return
  const n=Number(m[1])||'zero one two three four five six seven eight nine ten eleven twelve'.split(' ').indexOf(m[1].toLowerCase())
  const months=n*(/^year/i.test(m[3])?12:1)+(m[2]?6:0)
  const close=/closing/i.test(m[4])
  if(n<=0||months>360||m[2]&&!/^year/i.test(m[3]))return
  let day=''
  if(issue&&!close){
   const d=new Date(issue),before=d.getUTCDate()
   d.setUTCMonth(d.getUTCMonth()+months)
   if(d.getUTCDate()===before)day=d.toISOString().slice(0,10)
  }
  return {day,text:(close?'거래 완료':'발행')+' 후 '+months+'개월'}
 }
 const early=period('exercisable (?:beginning |commencing )?'),late=period('expire[sd]? (?:on the date that is )?')
 if(!start&&!a&&early){start=early.day;a=early.text}
 if(!end&&!b&&late){end=late.day;b=late.text}
 if(start&&end&&end<start||!start&&!end&&!a&&!b)return
 return {start,end,a,b}
}
export function active(t){
 const k=new Date(t+9*3600000),h=k.getUTCDay()*24+k.getUTCHours()
 return h>=34&&h<154
}
export function collect(feed,proof,events,today){
 if(!feed?.rows||!proof?.rows||!Object.keys(proof.rows).length)throw Error('missing source')
 for(const [acc,e] of Object.entries(proof.rows)){
  const r=feed.rows[acc]
  if(!r||!/^\d{10}-\d{2}-\d{6}$/.test(acc)||!Number.isSafeInteger(e.cik)||e.cik!==+r.cik||!/^\d{8}$/.test(r.filed))continue
  const symbols=r.symbols?.filter(t=>/^[A-Z][A-Z0-9.-]{0,9}$/.test(t)).slice(0,5).join(' · ')
  if(!symbols)continue
  for(const d of [...e.docs||[],...e.activity||[]]){
   if(!/^[-\w.]+\.(?:html?|txt)$/i.test(d.file))continue
   for(const s of d.quotes||d.lines||[]){
    if(typeof s!=='string'||s.length>850||/\b(?:waived|cancelled|canceled|terminated|superseded|extended to|termination of|options?|notes? due)\b/i.test(s))continue
    const split=s.split(/,? \(ii\) (?=[0-9])/i)
    const parts=split.length===2&&split.every(p=>/\bwarrants?\b/i.test(p)&&/\bexpir/i.test(p))?split:[s]
    for(const line of parts){
     const v=schedule94(line)
     if(!v?.end||v.end<=today||v.end.replaceAll('-','')<r.filed)continue
     const key=e.cik+'_'+v.end,old=events[key]
     if(old&&old.filed>=r.filed)continue
     events[key]={symbols,end:v.end,derived:!!v.b,filed:r.filed,sent:old?.sent||[],url:'https://www.sec.gov/Archives/edgar/data/'+e.cik+'/'+acc.replaceAll('-','')+'/'+d.file}
    }
   }
  }
 }
 for(const [k,v] of Object.entries(events))if(v.end<today)delete events[k]
}
export function plan(events,t){
 if(!active(t))return []
 const today=ny(t),out=[]
 for(const v of Object.values(events)){
  const left=(Date.parse(v.end)-Date.parse(today))/day
  for(const n of [30,7,1]){
   const target=Date.parse(v.end)-n*day,w=new Date(target).getUTCDay()
   const due=iso(target-(w===0?2:w===6?1:0)*day)
   if(today!==due||v.sent.includes(n)||left<1)continue
   const msg=['⏳ 워런트 만기 D-'+left+(left!==n?' · 주말 앞당김':''),v.symbols,'만기 '+v.end+' (미국 동부 기준'+(v.derived?' · 발행일 기준 계산':'')+')','근거 공시 '+v.filed.replace(/(....)(..)(..)/,'$1-$2-$3'),'공시 당시 조건이에요. 만기 변경이나 조기 행사 여부를 확인하세요.',v.url,site].join('\n')
   out.push({v,n,msg})
  }
 }
 return out
}
export async function deliver(events,clock,send,save){
 for(const {v,n,msg} of plan(events,clock())){
  if(!active(clock()))break
  await send(msg)
  v.sent.push(n)
  await save()
 }
}
async function main(){
 const token=process.env.TELEGRAM_BOT_TOKEN
 delete process.env.TELEGRAM_BOT_TOKEN
 const json=p=>JSON.parse(readFileSync(p,'utf8'))
 const file='history/calendar.json',events=existsSync(file)?json(file):{}
 const before=JSON.stringify(events)
 collect(json('feed.json'),json('warrants.json'),events,ny(Date.now()))
 console.log('Future issuer dates:',Object.keys(events).length,'due:',plan(events,Date.now()).length)
 if(process.argv.includes('--dry'))return
 const git=(...args)=>execFileSync('git',['-C','history',...args],{stdio:'pipe'})
 function save(){
  writeFileSync(file,JSON.stringify(events)+'\n')
  git('add','--sparse','--','calendar.json')
  git('-c','user.name=github-actions[bot]','-c','user.email=41898282+github-actions[bot]@users.noreply.github.com','commit','-m','Checkpoint warrant calendar [skip ci]')
  git('push','origin','HEAD:refs/heads/radar-expiry-95')
 }
 if(before!==JSON.stringify(events))save()
 if(!token||!/^\d+:[\w-]+$/.test(token))throw Error('configuration')
 const id=unlock(token,json('paired.json').box)
 console.log('Pairing verified')
 await deliver(events,Date.now,async text=>{
  const res=await fetch('https://api.telegram.org/bot'+token+'/sendMessage',{method:'POST',redirect:'error',signal:AbortSignal.timeout(18000),headers:{'Content-Type':'application/json'},body:JSON.stringify({chat_id:id,text,link_preview_options:{is_disabled:true}})})
  const body=await res.json()
  if(!res.ok||!body.ok||body.result?.chat?.id!==id||!body.result.message_id)throw Error('delivery')
 },async()=>{save();await sleep(1200)})
}
if(process.argv[1]&&import.meta.url===pathToFileURL(process.argv[1]).href)main().catch(()=>{console.error('Warrant calendar failed. Check data, pairing and checkpoint access.');process.exitCode=1})
