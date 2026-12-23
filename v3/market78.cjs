const fs=require('node:fs'),crypto=require('node:crypto')
const pub='MIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8AMIIBCgKCAQEAxQK4wFfvAcTEEFp8sDVnP1OZkMuq+1VqaRcmcEUaSTgMPWcizdVBp7J2xjEJZMlq11GOkzcyyfg6nPQsTs6zsZMEdEb2BrmtGZtRggm3Lhzdh9V0J8J0rsC/2zyYosUWZdtMVkBBhUWwdkXlqHgKpbK9wZTSfn9AbuEDLuSTZ+mKFGO+8AKzwye+YN6gRQ1DypU0mVWo5jZjIuv6U8hxDPGLqP2qpkKaHq8JCfoIDleiBvefiUdCESJi7yIgYtxq5tWADyPbY24Ml3QA3rNBF4tmkTWP9mTBnxFRs5kK97rlSDRFAacznE1SQ8j6IyPO6pxFCz7yWssu4FZjXdXsiwIDAQAB'
const now=new Date(), day=ms=>new Date(ms).toISOString().slice(0,10)
const symbolMap=new Map()
for(const row of fs.readFileSync('v3/monitor.tsv','utf8').trim().split('\n')){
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
 console.log(name,rows.length,date)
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
if(require.main===module)run()
module.exports={borrow,interest,floats,save}
