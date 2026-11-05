const {test}=require('node:test');
const assert=require('node:assert/strict');
const {exitTrade,charges,simulate}=require('../src/services/premium-simulation');
test('custom amounts and percentages use the actual entry premium',()=>{
 const rows=[bar({open:200,high:221,low:190,close:210})];
 const percent=exitTrade(rows,timestamp,'target_first',{mode:'percent',target:10,stop:5});
 assert.equal(percent.target_price,220);assert.equal(percent.stop_price,190);assert.equal(percent.exit,220);
 const amount=exitTrade(rows,timestamp,'target_first',{mode:'amount',target:12,stop:6});
 assert.equal(amount.exit,212);assert.equal(amount.stop_price,194);
 for(const settings of [{target:0},{stop:-1},{target:Infinity},{mode:'percent',stop:100},{mode:'invalid'}])
   assert.throws(()=>exitTrade(rows,timestamp,'stop_first',settings));
});
const timestamp='2026-01-02T04:30:00.000Z';
const bar=(extra={})=>({timestamp,open:100,high:111,low:94,close:102,volume:100,...extra});
test('ambiguous minute does not pretend OHLC gives order',()=>{
 assert.equal(exitTrade([bar()],timestamp).exit,95);
 assert.equal(exitTrade([bar()],timestamp,'target_first').exit,110);
 assert.equal(exitTrade([bar()],timestamp).ambiguous,true);
});
test('entry must be exact next open; gaps and duplicates halt held positions',()=>{
 assert.equal(exitTrade([bar()], '2026-01-02T04:29:00Z').missingEntry,true);
 const b=bar({high:103,low:98});
 assert.equal(exitTrade([b,{...b,timestamp:'2026-01-02T04:32:00Z'}],timestamp).unresolved,true);
 assert.equal(exitTrade([b,b],timestamp).unresolved,true);
 assert.equal(exitTrade([b,{...b,timestamp:'2026-01-02T04:31:00Z',open:90,low:89,close:92}],timestamp).exit,90);
});
test('STT switches April1, buy STT zero and GST base correct',()=>{
 assert.equal(charges(100,'buy','2026-01-02').stt,0);
 assert.equal(charges(100,'sell','2026-03-31').stt,6.5);
 assert.equal(charges(100,'sell','2026-04-01').stt,9.75);
 const c=charges(100,'buy','2026-01-02');assert.equal(c.gst,.18*(20+c.exchange+c.sebi));
});
test('single position, monthly accounting, unresolved account and cash constraint',async()=>{
 const signal={timestamp:'2026-01-02T04:29:00Z',as_of:timestamp,close:25000,ai_signal:'CALL'};
 const range={from_date:'2026-01-01',to_date:'2026-07-31'};
 const loadContract=async()=>({strike:25000,expiry:'2026-01-06',rows:[bar()]});
 const r=await simulate([signal,signal],range,{loadContract});
 assert.equal(r.scenarios[0].trades.length,1);assert.equal(r.scenarios[0].skipped[0].reason,'POSITION_OPEN');
 assert.equal(r.scenarios[0].monthly.length,7);assert.equal(r.scenarios[0].trades[0].gross,-325);
 assert.equal(r.scenarios[0].monthly[6].closing,r.scenarios[0].ending_balance);
 const missing=await simulate([signal],range,{loadContract:async()=>({rows:[bar({high:103,low:98})]})});
 assert.equal(missing.scenarios[0].ending_balance,null);assert.equal(missing.scenarios[0].monthly[0].closing,null);
 const cash=await simulate([signal],range,{loadContract:async()=>({rows:[bar({open:1000,high:1011,low:999,close:1005})]})});
 assert.equal(cash.scenarios[0].skipped[0].reason,'INSUFFICIENT_CASH');
});
