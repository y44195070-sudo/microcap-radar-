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
export function message(x){
 const stamp=new Date(x.ts*1000+32400000).toISOString().slice(5,16).replace('T',' ')
 const dot={'호재 후보':'🟢','악재 후보':'🔴'}[x.tag]||'⚪'
 return [dot+' [뉴스'+(x.priority?' · '+x.priority:'')+'] '+x.symbols.join(' · ')+' | '+x.tag,(x.topic?x.topic+' · ':'')+x.summary,x.title.replace(/[@\u0000-\u001f]/g,' '),x.source+' · '+stamp+' 한국시간',x.url].join('\n')
}
async function main(){
 const token=process.env.TELEGRAM_BOT_TOKEN
 delete process.env.TELEGRAM_BOT_TOKEN
 const file='news.json'
 const state=existsSync(file)?JSON.parse(execFileSync('python3',[dir+'news.py','recheck',file],{env:{PATH:process.env.PATH},maxBuffer:4000000})): {start:Math.floor(Date.now()/1000),sources:{},rows:[]}
 const git=(...args)=>execFileSync('git',args,{stdio:'pipe'})
 function save(){
  writeFileSync(file,JSON.stringify(state)+'\n')
  git('add','--',file)
  if(!git('diff','--cached','--name-only','--',file).length)return
  git('-c','user.name=github-actions[bot]','-c','user.email=41898282+github-actions[bot]@users.noreply.github.com','commit','-m','News checkpoint [skip ci]','--',file)
  git('push','origin','HEAD:refs/heads/radar-news-102')
 }
 let id
 try{id=unlock(token,JSON.parse(readFileSync('../paired/monitor/telegram.json')).box)}catch{}
 console.log('NEWS102 paired',!!id)
 state.deliveryReady=!!id
 const start=Date.now()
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
  console.log('NEWS102',feeds.map(x=>[x.name,x.count,x.rows.length,x.error||x.format]))
  success ||= feeds.some(x=>x.count)
  if(changed||i===0||i===4||previous!==state.rows.map(x=>x.key).join())save()
  if(!id||deliveryFailed)continue
  for(const x of state.rows.filter(x=>x.alert==='pending').reverse().slice(0,8)){
   if(!active(Date.now()))break
   try{
   const res=await fetch('https://api.telegram.org/bot'+token+'/sendMessage',{method:'POST',redirect:'error',headers:{'Content-Type':'application/json'},body:JSON.stringify({chat_id:id,text:message(x),link_preview_options:{is_disabled:true}}),signal:AbortSignal.timeout(12000)})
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
