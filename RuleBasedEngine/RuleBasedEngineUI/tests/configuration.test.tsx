import React from 'react';
import {afterEach,beforeEach,describe,expect,it,vi} from 'vitest';
import {cleanup,render,screen,waitFor} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {ConfigurationPanel} from '../src/ConfigurationPanel';
import {DEFAULTS} from '../src/types';

const config={id:'one',name:'Default',version:1,active:true,parameters:DEFAULTS,created_at:'2026-11-15T00:00:00Z',updated_at:'2026-11-15T00:00:00Z'};
beforeEach(()=>{vi.restoreAllMocks()});afterEach(cleanup);
describe('database configuration workflow',()=>{
 it('saves V2 independent entry and higher timeframes with the selected horizon',async()=>{
  const fetch=vi.fn().mockImplementation(async(path:string,options?:RequestInit)=>({ok:true,json:async()=>path==='/api/config/cache'?{synchronized:false,cached:null}:{...config,version:2,parameters:JSON.parse(String(options?.body)).parameters}}));vi.stubGlobal('fetch',fetch);
  render(<ConfigurationPanel configs={[config]} refresh={vi.fn().mockResolvedValue(undefined)} onSelected={vi.fn()} error={vi.fn()}/>);
  expect(screen.getByLabelText('Strategy')).toHaveValue('V2 / A5');
  expect(screen.queryByLabelText('Strategy version')).not.toBeInTheDocument();
  await userEvent.selectOptions(screen.getByLabelText('Entry timeframe'),'3m');
  await userEvent.selectOptions(screen.getByLabelText('Higher timeframe'),'15m');
  await userEvent.selectOptions(screen.getByLabelText('Prediction horizon'),'5');
  await userEvent.click(screen.getByText('Save Config'));
  await waitFor(()=>expect(fetch.mock.calls.some(c=>c[1]?.method==='PUT')).toBe(true));
  const saved=fetch.mock.calls.find(c=>c[1]?.method==='PUT');const p=JSON.parse(String(saved?.[1]?.body)).parameters;
  expect([p.strategy_version,p.entry_timeframe,p.higher_tf_timeframe,p.prediction_horizon_minutes]).toEqual(['v2','3m','15m',5]);
  expect(p.enable_pullback_entry).toBe(true);expect(p.max_ema_distance_atr).toBe(.75);
 });
 it('a configuration refresh cannot replace a new unsaved profile with the active one',async()=>{
  const fetch=vi.fn().mockResolvedValue({ok:true,json:async()=>({synchronized:false,cached:null})});vi.stubGlobal('fetch',fetch);
  const props={refresh:vi.fn(),onSelected:vi.fn(),error:vi.fn()};
  const view=render(<ConfigurationPanel configs={[config]} {...props}/>);
  await userEvent.selectOptions(screen.getByLabelText('Saved configuration'),'');
  await userEvent.clear(screen.getByLabelText('Configuration name'));await userEvent.type(screen.getByLabelText('Configuration name'),'My new setup');
  view.rerender(<ConfigurationPanel configs={[{...config}]} {...props}/>);
  expect(screen.getByLabelText('Saved configuration')).toHaveValue('');
  expect(screen.getByLabelText('Configuration name')).toHaveValue('My new setup');
 });
 it('fetch updates form from active database version, not unsaved local edits',async()=>{
  const response={configuration:{...config,version:2,parameters:{...DEFAULTS,candle_timeframe:'15m',entry_timeframe:'15m',prediction_horizon_minutes:3}},fetched_at:'2026-11-15T05:00:00Z'};
  const fetch=vi.fn().mockImplementation(async(path:string)=>({ok:true,json:async()=>path==='/api/config/cache'?{synchronized:false,cached:null}:response}));vi.stubGlobal('fetch',fetch);
  render(<ConfigurationPanel configs={[config]} refresh={vi.fn().mockResolvedValue(undefined)} onSelected={vi.fn()} error={vi.fn()}/>);
  await userEvent.click(screen.getByText('Fetch Config'));
  await waitFor(()=>expect(screen.getByLabelText('Entry timeframe')).toHaveValue('15m'));
  expect(screen.getByLabelText('Prediction horizon')).toHaveValue('3');
  const request=fetch.mock.calls.find(c=>c[0]==='/api/config/fetch');expect(request?.[1]?.method).toBe('POST');
  expect(screen.getByText('Python cache: Synchronized')).toBeInTheDocument();
 });
 it('saving and activation are separate requests and reset discards draft',async()=>{
  const fetch=vi.fn().mockImplementation(async(path:string)=>({ok:true,json:async()=>path==='/api/config/cache'?{synchronized:false,cached:null}:{...config,version:2}}));vi.stubGlobal('fetch',fetch);
  render(<ConfigurationPanel configs={[config]} refresh={vi.fn().mockResolvedValue(undefined)} onSelected={vi.fn()} error={vi.fn()}/>);
  await userEvent.selectOptions(screen.getByLabelText('Entry timeframe'),'30m');
  await userEvent.click(screen.getByText('Reset Form'));expect(screen.getByLabelText('Entry timeframe')).toHaveValue('1m');
  await userEvent.click(screen.getByText('Save Config'));
  await waitFor(()=>expect(fetch.mock.calls.some(c=>c[1]?.method==='PUT')).toBe(true));
  await userEvent.click(screen.getByText('Activate Config'));
  await waitFor(()=>expect(fetch.mock.calls.some(c=>c[0]==='/api/configs/one/activate')).toBe(true));
 });
 it('failed fetch preserves form and reports error',async()=>{
  vi.stubGlobal('fetch',vi.fn().mockResolvedValue({ok:false,json:async()=>({error:{message:'Database unavailable'}})}));const error=vi.fn();
  render(<ConfigurationPanel configs={[config]} refresh={vi.fn()} onSelected={vi.fn()} error={error}/>);
  await userEvent.selectOptions(screen.getByLabelText('Entry timeframe'),'10m');await userEvent.click(screen.getByText('Fetch Config'));
  await waitFor(()=>expect(error).toHaveBeenCalledWith('Database unavailable'));expect(screen.getByLabelText('Entry timeframe')).toHaveValue('10m');
 });
});
