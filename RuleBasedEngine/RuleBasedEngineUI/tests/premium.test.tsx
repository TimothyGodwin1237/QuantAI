import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {afterEach,describe,expect,it,vi} from 'vitest';
import {useState} from 'react';
import {PremiumRiskInputs} from '../src/PremiumRiskInputs';
import {defaultRisk,Risk} from '../src/premiumTypes';
import {PremiumSimulation} from '../src/PremiumSimulation';
import {OptionPremiumDialog} from '../src/OptionPremiumDialog';
import {Signal} from '../src/types';

vi.mock('../src/CandlestickChart',()=>({CandlestickChart:()=> <div>Real chart component boundary</div>}));
afterEach(()=>{cleanup();vi.unstubAllGlobals()});
describe('premium controls',()=>{
 it('defaults to amount10/5; percentage conversion displays actual entry and validates SL',()=>{
  function Wrapper(){const [risk,setRisk]=useState<Risk>(defaultRisk);return <PremiumRiskInputs value={risk} onChange={setRisk} entry={200}/>}
  render(<Wrapper/>);expect(screen.getByLabelText('Take profit')).toHaveValue(10);expect(screen.getByLabelText('Stop loss')).toHaveValue(5);
  fireEvent.click(screen.getByRole('button',{name:'% Percentage'}));expect(screen.getByText(/TP.*20\.00/)).toBeVisible();
  fireEvent.change(screen.getByLabelText('Stop loss'),{target:{value:'100'}});expect(screen.getByRole('alert')).toHaveTextContent('below 100%');
 });
 it('requires completed playback and submits risk separately from rule configuration',()=>{
  const calculate=vi.fn();const props={premium:{state:'idle' as const},onCalculate:calculate,onTrade:vi.fn(),scenario:'stop_first',setScenario:vi.fn()};
  const {rerender}=render(<PremiumSimulation {...props} status="playing"/>);expect(screen.getByRole('button',{name:'Calculate premium results'})).toBeDisabled();
  rerender(<PremiumSimulation {...props} status="complete"/>);fireEvent.click(screen.getByRole('button',{name:'Calculate premium results'}));expect(calculate).toHaveBeenCalledWith(defaultRisk);
 });
 it('dialog has chart and P&L tabs; NO TRADE cannot create a simulated trade',async()=>{
  const fetch=vi.fn().mockResolvedValue({ok:true,json:async()=>({expiry_date:null,total_candles:0,candles:[]})});vi.stubGlobal('fetch',fetch);
  const signal={as_of:'2026-07-02T04:00:00Z',signal:'NO TRADE',price:24000,reasons:['NO_BREAKOUT']} as Signal;
  const close=vi.fn();render(<OptionPremiumDialog signal={signal} complete={true} through="2026-07-02T04:00Z" runId="test" scenario="stop_first" onClose={close}/>);
  expect(screen.getByRole('dialog')).toBeVisible();await waitFor(()=>expect(fetch).toHaveBeenCalledTimes(1));
  const url=String(fetch.mock.calls[0][0]);expect(url).toContain('03%3A59%3A00');expect(url).toContain('strike=24000');expect(url).toContain('context_sessions=2');expect(url).not.toContain('through=');
  fireEvent.click(screen.getByRole('tab',{name:'Profit & Loss'}));expect(screen.getByRole('button',{name:'Recalculate this trade'})).toBeDisabled();
  fireEvent.keyDown(document,{key:'Escape'});expect(close).toHaveBeenCalledTimes(1);
 });
});

it('automatically calculates P&L for the chart selection, and recalculates only when requested after risk edits',async()=>{
 const fetch=vi.fn().mockImplementation(async(path:string,options?:RequestInit)=>({ok:true,json:async()=>options?.method==='POST'?{settings:defaultRisk,lot_size:65,scenarios:[{ambiguity:'stop_first',trades:[],skipped:[{timestamp:'2026-07-02T03:59:00.000Z',reason:'MISSING_ENTRY_QUOTE'}],halted:null}]}:{expiry_date:'2026-07-07',total_candles:0,candles:[]}}));vi.stubGlobal('fetch',fetch);
 const signal={as_of:'2026-07-02T04:00:00Z',signal:'CALL',price:24000,reasons:[]} as Signal;
 render(<OptionPremiumDialog signal={signal} complete={true} runId="test" scenario="stop_first" onClose={vi.fn()}/>);
 await waitFor(()=>expect(fetch).toHaveBeenCalledTimes(1));
 fireEvent.click(screen.getByRole('button',{name:'PUT',exact:true}));
 fireEvent.click(screen.getByRole('button',{name:/OTM \+1/}));
 await waitFor(()=>expect(String(fetch.mock.calls.at(-1)?.[0])).toContain('strike=23950'));
 fireEvent.click(screen.getByRole('tab',{name:'Profit & Loss'}));
 await waitFor(()=>expect(fetch.mock.calls.filter(c=>c[1]?.method==='POST')).toHaveLength(1));
 let posts=fetch.mock.calls.filter(c=>c[1]?.method==='POST');
 expect(JSON.parse(String(posts[0][1]?.body))).toMatchObject({option_type:'PUT',strike:23950,expiry_date:'2026-07-07',settings:defaultRisk});
 await waitFor(()=>expect(screen.getByRole('button',{name:'Recalculate this trade'})).toBeEnabled());
 fireEvent.change(screen.getByLabelText('Take profit'),{target:{value:'15'}});
 expect(fetch.mock.calls.filter(c=>c[1]?.method==='POST')).toHaveLength(1);
 fireEvent.click(screen.getByRole('button',{name:'Recalculate this trade'}));
 await waitFor(()=>expect(fetch.mock.calls.filter(c=>c[1]?.method==='POST')).toHaveLength(2));
 posts=fetch.mock.calls.filter(c=>c[1]?.method==='POST');expect(JSON.parse(String(posts[1][1]?.body)).settings.target).toBe(15);
 fireEvent.click(screen.getByRole('tab',{name:'Premium Chart'}));
 fireEvent.click(screen.getByRole('button',{name:'CALL',exact:true}));
 await waitFor(()=>expect(String(fetch.mock.calls.at(-1)?.[0])).toContain('strike=24050'));
 fireEvent.click(screen.getByRole('tab',{name:'Profit & Loss'}));
 await waitFor(()=>expect(fetch.mock.calls.filter(c=>c[1]?.method==='POST')).toHaveLength(3));
 posts=fetch.mock.calls.filter(c=>c[1]?.method==='POST');expect(JSON.parse(String(posts[2][1]?.body))).toMatchObject({option_type:'CALL',strike:24050});
});

it('unfinished replay keeps the historical context bounded by its replay clock',async()=>{
 const fetch=vi.fn().mockResolvedValue({ok:true,json:async()=>({expiry_date:null,total_candles:0,candles:[]})});vi.stubGlobal('fetch',fetch);
 const signal={as_of:'2026-07-02T04:00:00Z',signal:'CALL',price:24000,reasons:[]} as Signal;
 render(<OptionPremiumDialog signal={signal} complete={false} through="2026-07-02T04:02:00Z" scenario="stop_first" onClose={vi.fn()}/>);
 await waitFor(()=>expect(fetch).toHaveBeenCalledTimes(1));
 const url=new URL(String(fetch.mock.calls[0][0]),'http://localhost');
 expect(url.searchParams.get('through')).toBe('2026-07-02T04:02:00Z');expect(url.searchParams.get('context_sessions')).toBe('2');
});
