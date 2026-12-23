const fs=require('node:fs'),crypto=require('node:crypto')
const pub='MIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8AMIIBCgKCAQEAxQK4wFfvAcTEEFp8sDVnP1OZkMuq+1VqaRcmcEUaSTgMPWcizdVBp7J2xjEJZMlq11GOkzcyyfg6nPQsTs6zsZMEdEb2BrmtGZtRggm3Lhzdh9V0J8J0rsC/2zyYosUWZdtMVkBBhUWwdkXlqHgKpbK9wZTSfn9AbuEDLuSTZ+mKFGO+8AKzwye+YN6gRQ1DypU0mVWo5jZjIuv6U8hxDPGLqP2qpkKaHq8JCfoIDleiBvefiUdCESJi7yIgYtxq5tWADyPbY24Ml3QA3rNBF4tmkTWP9mTBnxFRs5kK97rlSDRFAacznE1SQ8j6IyPO6pxFCz7yWssu4FZjXdXsiwIDAQAB'
const now=new Date(), day=ms=>new Date(ms).toISOString().slice(0,10)
function save(name,date,rows){
 const data=Buffer.from(JSON.stringify({version:1,checked:now.toISOString(),date,rows}))
 const key=crypto.randomBytes(32),iv=crypto.randomBytes(12)
 const cipher=crypto.createCipheriv('aes-256-gcm',key,iv)
 const body=Buffer.concat([cipher.update(data),cipher.final(),cipher.getAuthTag()])
 const wrapped=crypto.publicEncrypt({key:Buffer.from(pub,'base64'),format:'der',type:'spki',oaepHash:'sha256',padding:crypto.constants.RSA_PKCS1_OAEP_PADDING},key)
 fs.writeFileSync('out/'+name+'.json',JSON.stringify([wrapped,iv,body].map(b=>b.toString('base64'))))
 console.log(name,rows.length,date)
}
const et=t=>new Intl.DateTimeFormat('sv-SE',{timeZone:'America/New_York'}).format(t)
const today=et(now),byTicker=new Map()
for(const row of fs.readFileSync('v3/monitor.tsv','utf8').trim().split('\n')){
 const [id,tickers]=row.split('\t')
 for(const t of tickers.split(','))if(/^[A-Z]{1,5}$/.test(t))byTicker.set(t,byTicker.has(t)?null:+id)
}
let calls=0
async function query(path){
 if(calls++)await new Promise(r=>setTimeout(r,13000))
 const url=new URL(path,'https://api.massive.com')
 if(url.origin!=='https://api.massive.com')throw Error('origin')
 const res=await fetch(url,{headers:{Authorization:'Bearer '+process.env.MASSIVE_KEY},redirect:'error',signal:AbortSignal.timeout(25000)})
 if(!res.ok){console.log('provider status',res.status);return {}}
 return res.json()
}
async function run(){
 if(!process.env.MASSIVE_KEY)throw Error('key')
 const prices=new Map(),split=new Map()
 const snap=await query('/v2/snapshot/locale/us/markets/stocks/tickers')
 for(const x of snap.tickers||[]){
  const {t,c}=x.min||{}
  if(byTicker.get(x.ticker)&&Number.isFinite(c)&&c>0&&Number.isSafeInteger(t)&&t<=+now&&now-t<3600000)prices.set(x.ticker,[c,t,'minute'])
 }
 console.log('minute coverage',prices.size)
 for(let i=Number(+new Intl.DateTimeFormat('en-US',{hour:'2-digit',hourCycle:'h23',timeZone:'America/New_York'}).format(now)<17);i<=6;i++){
  const d=day(Date.parse(today)-86400000*i)
  if([0,6].includes(new Date(d).getUTCDay()))continue
  const p=await query('/v2/aggs/grouped/locale/us/market/stocks/'+d+'?adjusted=false')
  if(!p.results?.length)continue
  for(const {T,c,t} of p.results)if(byTicker.get(T)&&!prices.has(T)&&Number.isFinite(c)&&c>0&&Number.isSafeInteger(t)&&et(t)===d)prices.set(T,[c,d,'close'])
  break
 }
 if(prices.size<100)throw Error('coverage')
 let since=day(Date.parse(today)-365*86400000)
 let path='/stocks/v1/splits?sort=execution_date.desc&limit=5000&execution_date.gte='+since+'&execution_date.lte='+today
 let complete=false
 for(let i=0;i<4&&path;i++){
  const p=await query(path)
  if(!Array.isArray(p.results)||!p.results.length)break
  for(const x of p.results){
   if(!/^20\d\d-\d\d-\d\d$/.test(x.execution_date)||!x.ticker)throw Error('split schema')
   if(x.execution_date>(split.get(x.ticker)||''))split.set(x.ticker,x.execution_date)
  }
  path=p.next_url;complete=!path
 }
 console.log('split coverage',complete,split.size)
 const rows=[...prices].map(([s,a])=>[s,byTicker.get(s),...a,complete?since:null,split.get(s)||null])
 save('prices',today,rows)
}
run().catch(e=>{console.error('price collection failed',e.name);process.exitCode=1})
