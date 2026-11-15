import {test,expect} from '@playwright/test';
import {mkdirSync,writeFileSync} from 'node:fs';

test('V2 saved profile replays through shared pipeline without legacy controls',async({page,request})=>{
 test.setTimeout(120000);
 const active=await (await request.get('/api/configs/active')).json();
 await page.goto('/');await expect(page.getByLabel('Saved configuration')).toHaveValue(active.id);
 await page.getByLabel('Saved configuration').selectOption('');
 await page.getByLabel('Configuration name').fill('V2 pullback HTF ATR - verified sample');
 await expect(page.getByLabel('Strategy')).toHaveValue('V2 / A5');
 await expect(page.getByRole('button',{name:'Ablation Analysis',exact:true})).toHaveCount(0);
 const savedResponse=page.waitForResponse(r=>r.url().endsWith('/api/configs')&&r.request().method()==='POST');
 await page.getByRole('button',{name:'Save Config',exact:true}).click();
 const config=await (await savedResponse).json();expect(config.parameters.candle_timeframe).toBe('1m');expect(config.parameters.higher_tf_timeframe).toBe('5m');expect(config.active).toBe(false);
 const dates=page.locator('input[type="date"]');await dates.nth(0).fill('2025-07-01');await dates.nth(1).fill('2025-07-10');
 await page.getByLabel('Playback speed').selectOption('max');
 const runResponse=page.waitForResponse(r=>r.url().endsWith('/api/backtests')&&r.request().method()==='POST');
 await page.getByRole('button',{name:'Run Backtest',exact:true}).click();const run=await (await runResponse).json();
 await expect(page.locator('.status').first()).toHaveText('complete',{timeout:90000});
 const complete=await (await request.get('/api/backtests/'+run.id)).json();expect(complete.metrics.prediction_count).toBe(3000);
 const rows=await (await request.get(`/api/backtests/${run.id}/signals?limit=5000`)).json();
 for(const r of rows.rows){if(r.higher_as_of)expect(Date.parse(r.higher_as_of)).toBeLessThanOrEqual(Date.parse(r.as_of));}
 expect(rows.rows.some((r:{atr:number|null})=>r.atr!=null)).toBe(true);
 const after=await (await request.get('/api/configs/active')).json();expect([after.id,after.version]).toEqual([active.id,active.version]);
 await page.screenshot({path:'tests/browser/v2-only.png',fullPage:true});
 await page.setViewportSize({width:390,height:844});await page.waitForFunction(()=>document.documentElement.scrollWidth<=innerWidth);
 mkdirSync('tests/browser/receipts',{recursive:true});writeFileSync('tests/browser/receipts/v2.json',JSON.stringify({run_id:run.id,config_id:config.id,metrics:complete.metrics},null,2));
});
