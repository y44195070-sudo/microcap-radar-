import assert from 'node:assert/strict'
import {active,collect,plan,deliver} from './expiry.mjs'
const date=s=>Date.parse(s+'T06:17:00Z')
assert.equal(active(Date.parse('2026-12-28T00:59Z')),false)
assert.equal(active(Date.parse('2026-12-28T01:00Z')),true)
assert.equal(active(Date.parse('2027-01-02T00:59Z')),true)
assert.equal(active(Date.parse('2027-01-02T01:00Z')),false)
const acc='0000000001-26-000001',r={symbols:['ABC'],cik:1,filed:'20261210'},feed={rows:{[acc]:r}}
const source={rows:{[acc]:{cik:1,docs:[{file:'a.htm',quotes:['The warrants expire on January 24, 2027.','Warrants expire five years from issuance.','The warrants expire on January 24, 2027.','Warrants would expire on January 25, 2027.']}]}}}
const events={}
collect(feed,source,events,'2026-12-20')
assert.equal(Object.keys(events).length,1)
for(const [d,n] of [['2026-12-25',30],['2027-01-15',7],['2027-01-22',1]])assert.deepEqual(plan(events,date(d)).map(x=>x.n),[n])
assert.equal(plan(events,date('2027-01-23')).length,0)
const clock=()=>date('2027-01-22')
assert.match(plan(events,clock())[0].msg,/D-2 · 주말/)
await assert.rejects(deliver(events,clock,async()=>{throw Error('offline')},()=>assert.fail()))
let saved=0
await deliver(events,clock,async text=>assert.match(text,/ABC/),()=>saved++)
collect(feed,source,events,'2027-01-22')
assert.equal(saved,1)
assert.equal(plan(events,clock()).length,0)
collect(feed,source,events,'2027-01-25')
assert.deepEqual(events,{})
const simple={'x':{end:'2027-01-28',sent:[],filed:'20261220'}}
for(const [d,n] of [['2026-12-29',30],['2027-01-21',7],['2027-01-27',1]])assert.match(plan(simple,date(d))[0].msg,new RegExp('D-'+n+'\\n'))
console.log('Expiry tests passed')
