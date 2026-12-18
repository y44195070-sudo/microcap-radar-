import {pairing,lock,unlock,batches,drain} from './telegram.mjs'
import assert from 'node:assert/strict'
const now=Date.now(),code='sample_test_1234'
const msg={message:{from:{id:123},chat:{id:123,type:'private'},date:Math.floor(now/1000),text:'/start '+code}}
assert.equal(pairing([msg],code,now),123)
assert.equal(pairing([msg],code+'x',now),undefined)
assert.equal(pairing([msg],code,now+86401000),undefined)
const group=structuredClone(msg);group.message.chat.type='group'
assert.equal(pairing([group],code,now),undefined)
const other=structuredClone(msg);other.message.chat.id=other.message.from.id=456
assert.throws(()=>pairing([msg,other],code,now))
const box=lock('test',123)
assert.equal(unlock('test',box),123)
assert.throws(()=>unlock('wrong',box))
const rows={}
for(let i=0;i<22;i++){
 const a='0000000012-26-'+String(i).padStart(6,'0')
 rows[a]={first_seen:new Date(now).toISOString(),updated:new Date(now).toISOString(),cik:12,symbols:['TEST'],form:'8-K',stage:i?'pending_analysis':'baseline',url:'https://www.sec.gov/Archives/edgar/data/12/'+a.replaceAll('-','')+'/'+a+'-index.htm'}
}
const feed={rows,version:1,summary:{stored:22}},s={start:now-1,sent:[]}
assert.equal(batches(feed,{...s,start:now}).length,0)
const b=batches(feed,s)
assert.deepEqual(b.map(x=>x.ids.length),[10,10,1])
assert(b.every(x=>x.text.length<4096))
s.sent=b.flatMap(x=>x.ids)
assert.equal(batches(feed,s).length,0)
const row=Object.values(rows)[1]
row.analysis={form:'8-K',cik:12,kind:'issued57',facts:[['발행 언급량','12,345주']]}
assert.match(batches(feed,{...s,sent:[]})[0].text,/시점 확인 필요 · 12,345주/)
row.analysis.cik=99
assert.doesNotMatch(batches(feed,{...s,sent:[]})[0].text,/12,345주/)
row.filed='20261217'
row.analysis={form:'8-K',cik:12,filed:row.filed,kind:'news59',signal:'악재',title:'상장 요건 미달'}
assert.match(batches(feed,{...s,sent:[]})[0].text,/🔴 악재 · 상장 요건 미달/)
row.analysis.title+=' @example'
assert.doesNotMatch(batches(feed,{...s,sent:[]})[0].text,/상장 요건 미달/)
Object.values(rows)[1].url='https://example.org/'
assert.throws(()=>batches(feed,{...s,sent:[]}))
const wave={version:1,summary:{stored:421},rows:{}}
for(let i=1;i<=421;i++){
 const key='0000000012-26-'+String(i).padStart(6,'0')
 wave.rows[key]={...rows[Object.keys(rows)[2]],url:'https://www.sec.gov/Archives/edgar/data/12/'+key.replaceAll('-','')+'/'+key+'-index.htm'}
}
let state={start:now-1,sent:[]},calls=0,committed=[]
const save=x=>{committed=x.sent.slice()},skip=()=>{}
await assert.rejects(drain(wave,state,()=>{if(++calls===31)throw Error('offline')},save,skip),/offline/)
assert.equal(committed.length,300)
state={start:now-1,sent:committed.slice()}
calls=0
await drain(wave,state,()=>calls++,save,skip)
assert.equal(calls,13)
assert.equal(committed.length,421)
assert.equal(new Set(committed).size,421)
await drain(wave,state,()=>calls++,save,skip)
assert.equal(calls,13)
console.log('22 checks passed')
