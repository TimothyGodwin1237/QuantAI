import {test,expect} from '@playwright/test';
test('premium results use completed replay, switch scenarios, and reset cleanly',async({page})=>{
 const errors=[];page.on('pageerror',e=>errors.push(e.message));
 await page.route('**/api/health',r=>r.fulfill({json:{database:{candleCount:1}}}));
 await page.route('**/api/models',r=>r.fulfill({json:{models:[{id:'test-model'}]}}));
 const candle={timestamp:'2026-01-02T04:29:00Z',open:25000,high:25010,low:24990,close:25000,volume:100,ai_signal:'CALL'};
 const trade={signal_time:candle.timestamp,entry_time:'2026-01-02T04:30:00Z',exit_time:'2026-01-02T04:31:00Z',side:'CALL',strike:25000,expiry:'2026-01-06',entry:100,exit:95,gross:-325,fees:60,net:-385,balance:49615,reason:'SL',charges:{buy:{brokerage:20,exchange:2,sebi:0.01,gst:4,stamp:1,stt:0,total:27.01},sell:{brokerage:20,exchange:2,sebi:0.01,gst:4,stamp:0,stt:6.5,total:32.51}}};
 const monthly=[{month:'2026-01',trades:1,tp:0,sl:1,time_exits:0,ambiguous:1,gross:-325,fees:60,net:-385,closing:49615}];
 const result={range:{from_date:'2026-01-01',to_date:'2026-07-31'},signals:1,lot_size:65,assumptions:['Historical simulation'],sources:[],scenarios:[
  {ambiguity:'stop_first',ending_balance:49615,monthly,trades:[trade],skipped:[]},
  {ambiguity:'target_first',ending_balance:50590,monthly:[{...monthly[0],closing:50590}],trades:[],skipped:[]}]};
 let sentSettings;
 await page.route('**/api/premium-trade',async route=>{const body=route.request().postDataJSON();sentSettings=body.settings;await route.fulfill({json:{...result,settings:body.settings,target:body.settings.target,stop:body.settings.stop}});});
 await page.routeWebSocket('**/ws/replay',ws=>ws.onMessage(raw=>{
  const m=JSON.parse(raw);
  if(m.action==='play'){ws.send(JSON.stringify({type:'reset',replay_id:'1'}));ws.send(JSON.stringify({type:'candle',replay_id:'1',sequence:1,total:1,candle}));ws.send(JSON.stringify({type:'status',replay_id:'1',state:'complete',capabilities:{premium_simulation:true}}));}
  if(m.action==='premium_simulation')ws.send(JSON.stringify({type:'premium_result',replay_id:'1',result}));
  if(m.action==='reset')ws.send(JSON.stringify({type:'reset',replay_id:'2'}));
 }));
 await page.goto('/');
 const calculate=page.getByRole('button',{name:'Calculate premium results'});
 await expect(calculate).toBeDisabled();
 await page.getByRole('button',{name:'Play',exact:true}).click();await expect(calculate).toBeEnabled();
 await expect(page.getByLabel('Take profit',{exact:true})).toHaveValue('10');
 await expect(page.getByLabel('Stop loss',{exact:true})).toHaveValue('5');
 await calculate.click();await expect(page.getByText('Ending balance: ₹49,615.00')).toBeVisible();
 await page.getByText('Overall charges breakdown (completed trades)').click();
 await expect(page.getByRole('heading',{name:'Buy / sell fee totals'})).toBeVisible();
 await page.getByRole('button',{name:'Table View',exact:true}).click();
 const row=page.locator('tr[aria-label^="Show candle"]').first();
 await row.click();await page.getByRole('button',{name:'Table View',exact:true}).click();
 await row.getByRole('button',{name:/View Premiums/i}).click();
 await page.getByRole('tab',{name:'Profit & Loss',exact:true}).click();
 await expect(page.getByTestId('trade-pnl')).toContainText('Net P&L:');
 await expect(page.getByTestId('trade-pnl')).toContainText('SEBI fees');
 const dialog=page.getByRole('dialog');
 await dialog.getByLabel('TP/SL units').selectOption('percent');
 await expect(dialog.getByText('\u20b910.00 premium gain')).toBeVisible();
 await expect(dialog.getByText('\u20b95.00 premium loss')).toBeVisible();
 await dialog.getByLabel('Take profit',{exact:true}).fill('12');
 await dialog.getByRole('button',{name:'Recalculate this trade'}).click();
 await expect(dialog.getByText(/Isolated scenario starts/)).toBeVisible();
 expect(sentSettings).toEqual({mode:'percent',target:'12',stop:5});
 await page.keyboard.press('Escape');
 await page.getByLabel('Ambiguous minute assumption').selectOption('target_first');
 await expect(page.getByText('Ending balance: ₹50,590.00')).toBeVisible();
 await expect(page.getByRole('button',{name:'Download full report'})).toBeVisible();
 await page.getByRole('button',{name:/Reset/}).click();await expect(page.getByText(/Ending balance:/)).toHaveCount(0);
 expect(errors).toEqual([]);
});
