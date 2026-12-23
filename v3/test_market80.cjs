const {deliver,seal,openBox,active}=require('./market80.cjs')
const assert=require('node:assert/strict')
async function test(){
 const ms=Date.parse('2026-12-23T10:55:00Z')
 const prev={date:'2026-12-23 05:30:00',checked:new Date(ms-900000).toISOString(),rows:[['ACU',2098,30,20000]]}
 const cur={date:'2026-12-23 05:45:00',checked:new Date(ms).toISOString(),rows:[['ACU',2098,50,10000]]}
 const feed={rows:{}},msgs=[],send=t=>msgs.push(t),save=()=>{},s={}
 await deliver(s,prev,null,feed,send,save,ms)
 assert.equal(msgs.length,0)
 await assert.rejects(deliver(s,cur,null,feed,()=>{throw Error()},save,ms))
 assert.equal(s.queue.length,1)
 const key=Buffer.alloc(32),box=seal(key,s)
 assert.throws(()=>openBox(Buffer.alloc(32,1),box))
 const restored=openBox(key,box)
 for(let i=0;i<2;i++)await deliver(restored,cur,null,feed,send,save,ms)
 assert.equal(msgs.length,1)
 assert.match(msgs[0],/두 조건/)
 assert.ok(msgs[0].includes('?borrow=ACU-2098'))
 const rows=[...prev.rows,['BKTI',2186,2,40000]]
 const next=[...cur.rows,['BKTI',2186,3,0]]
 await deliver({borrow:{...prev,rows}},{...cur,rows:next},null,feed,text=>{
  assert.ok(text.includes('?borrow=ACU-2098')&&text.includes('?borrow=BKTI-2186'))
 },save,ms)
 await deliver({borrow:prev},cur,null,{rows:{a:{analysis:{category:'병합'},filed:'20261223',cik:2098}}},send,save,ms)
 await deliver({borrow:{...prev,date:'2026-12-23 05:14:59'}},cur,null,feed,send,save,ms)
 await deliver({borrow:prev},{...cur,rows:[['ACU',2098,49.99,10001]]},null,feed,send,save,ms)
 assert.equal(msgs.length,1)
 for(const [date,on] of [['21T00:59',false],['21T01:00',true],['26T00:59',true],['26T01:00',false]])assert.equal(active(Date.parse('2026-12-'+date+'Z')),on)
}
test().catch(e=>{console.error(e);process.exitCode=1})
