import assert from 'node:assert/strict'
import {active,merge,message} from './news.mjs'
import {execFileSync} from 'node:child_process'
assert.equal(active(Date.parse('2026-12-28T01:00Z')),true)
assert.equal(active(Date.parse('2026-12-28T00:59Z')),false)
assert.equal(active(Date.parse('2027-01-02T01:00Z')),false)
assert.equal(active(Date.parse('2027-01-02T00:59Z')),true)
let s={rows:[],sources:{},start:10}
const feed=(key,ts)=>({name:'G',count:1,rows:[{key,ts,url:key,title:'t',symbols:['ABC']}]})
merge(s,[feed('a',11)],12)
assert.equal(s.rows[0].alert,'history')
merge(s,[feed('b',13),feed('b',13)],14)
assert.equal(s.rows.length,2)
assert.equal(s.rows[0].alert,'pending')
assert.match(message(s.rows[0]),/뉴스.*ABC/)
merge(s,[{name:'G',rows:[],count:0,error:'403'}],15)
assert.equal(s.sources.G.lastOK,14)
execFileSync('python3',['-B','-c',`
from news import *
for name,url in FEEDS.items():
    link='https://'+urlsplit(url).netloc+'/news-release/a.html'
    def fixture(t):
        data=f'<rss><channel><item><title>{t}</title><description>(Nasdaq: ABC)</description><link>{link}</link><pubDate>Tue, 29 Dec 2026 08:00 GMT</pubDate></item></channel></rss>'.encode()
        return parse(data,name,{'ABC'},int(datetime(2026,12,29,8,1,tzinfo=timezone.utc).timestamp()))[1]
    assert fixture('Receives FDA approval')[0]['tag']=='호재 후보'
    assert fixture('Pricing of a public offering')[0]['tag']=='악재 후보'
    assert fixture('Plans to obtain FDA approval')[0]['tag']=='판단 보류'
    assert not fixture('Shareholder alert')
    assert not fixture('class action lawsuit')
`])
