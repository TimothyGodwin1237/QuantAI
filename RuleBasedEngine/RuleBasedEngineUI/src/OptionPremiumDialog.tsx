import {useEffect,useRef,useState} from 'react';
import {createPortal} from 'react-dom';
import {X,ChartCandlestick,ReceiptText} from 'lucide-react';
import {api} from './api';
import {CandlestickChart} from './CandlestickChart';
import {Candle,Signal,time} from './types';
import {ChargesBreakdown} from './PremiumSimulation';
import {defaultRisk,money,PremiumResult,Risk,validRisk} from './premiumTypes';
import {PremiumRiskInputs} from './PremiumRiskInputs';

interface Quotes {strike:number;option_type:string;expiry_date:string|null;total_candles:number;window_start?:string;window_end?:string;candles:(Candle&{open_interest:number|null;implied_volatility:number|null})[];note:string}
export function OptionPremiumDialog({signal,runId,through,complete,result,scenario,onClose}:{signal:Signal;runId?:string;through?:string;complete:boolean;result?:PremiumResult;scenario:string;onClose:()=>void}){
 const [tab,setTab]=useState<'chart'|'pnl'>('chart');const [side,setSide]=useState<'CALL'|'PUT'>(signal.signal==='PUT'?'PUT':'CALL');const [offset,setOffset]=useState(0);const [chartRange,setChartRange]=useState<'all'|'signal'>('all');
 const [quotes,setQuotes]=useState<Quotes|null>(null);const [loading,setLoading]=useState(false);const [error,setError]=useState('');
 const [settings,setSettings]=useState<Risk>(result?.settings||defaultRisk);const [local,setLocal]=useState<{key:string;result:PremiumResult}>();const [busy,setBusy]=useState(false);const [pnlError,setPnlError]=useState('');
 const dialog=useRef<HTMLDivElement>(null);const abort=useRef<AbortController|null>(null);
 const anchor=new Date(Date.parse(signal.as_of)-60000).toISOString();const atm=signal.price==null?0:Math.floor(signal.price/50+.5)*50;const strike=atm+offset*50*(side==='CALL'?1:-1);
 const selectionKey=[signal.as_of,side,strike,quotes?.expiry_date||''].join('|');
 const shown=local?.key===selectionKey?local.result:undefined;const current=shown?.scenarios.find(s=>s.ambiguity===scenario);const same=(at:string)=>Date.parse(at)===Date.parse(anchor);
 const trade=current?.trades.find(t=>same(t.signal_time));const skip=current?.skipped.find(s=>same(s.timestamp));
 useEffect(()=>{
  const previous=document.activeElement as HTMLElement|null;const overflow=document.body.style.overflow;document.body.style.overflow='hidden';dialog.current?.focus();
  const key=(e:KeyboardEvent)=>{if(e.key==='Escape')onClose();if(e.key==='Tab'){
   const items=dialog.current?.querySelectorAll<HTMLElement>('button:not(:disabled),input:not(:disabled),select:not(:disabled),a[href],[tabindex="0"]');if(!items?.length)return;
   const first=items[0],last=items[items.length-1];if(e.shiftKey&&(document.activeElement===first||document.activeElement===dialog.current)){last.focus();e.preventDefault()}else if(!e.shiftKey&&document.activeElement===last){first.focus();e.preventDefault()}
  }};document.addEventListener('keydown',key);return()=>{document.body.style.overflow=overflow;document.removeEventListener('keydown',key);previous?.focus();abort.current?.abort()};
 },[onClose]);
 useEffect(()=>{
  if(!atm)return;const controller=new AbortController();setLoading(true);setQuotes(null);setError('');
  const p=new URLSearchParams({timestamp:anchor,option_type:side,strike:String(strike),context_sessions:'2',...(!complete&&through?{through}:{})});
  api<Quotes>('/option-candles?'+p.toString(),'GET',undefined,controller.signal).then(value=>{if(!controller.signal.aborted)setQuotes(value)}).catch(e=>{if(!controller.signal.aborted)setError(e.message)}).finally(()=>{if(!controller.signal.aborted)setLoading(false)});
  return()=>controller.abort();
 },[anchor,side,strike,atm,through,complete]);
 const calculate=async()=>{
  if(!complete||!runId||signal.signal==='NO TRADE'||!quotes?.expiry_date||!validRisk(settings))return;
  abort.current?.abort();const controller=new AbortController();abort.current=controller;setBusy(true);setPnlError('');
  try{const r=await api<PremiumResult>('/premium-trade','POST',{run_id:runId,as_of:signal.as_of,settings,option_type:side,strike,expiry_date:quotes.expiry_date},controller.signal);if(!controller.signal.aborted)setLocal({key:selectionKey,result:r})}catch(e){if(!controller.signal.aborted)setPnlError((e as Error).message)}finally{if(!controller.signal.aborted)setBusy(false)}
 };
 const calculateRef=useRef(calculate);calculateRef.current=calculate;
 useEffect(()=>{
  abort.current?.abort();setBusy(false);setPnlError('');
  if(tab==='pnl')void calculateRef.current();
  return()=>abort.current?.abort();
 },[tab,selectionKey,complete,runId]);
 const candles=(quotes?.candles||[]).map(c=>({...c,as_of:new Date(Date.parse(c.timestamp)+60000).toISOString()}));
 return createPortal(<div className="modal-backdrop" onMouseDown={e=>{if(e.target===e.currentTarget)onClose()}}><div className="option-dialog" role="dialog" aria-modal="true" aria-labelledby="option-title" tabIndex={-1} ref={dialog}>
 <div className="dialog-heading"><div><h2 id="option-title">Option Premium Analysis <span className={`signal ${signal.signal.toLowerCase().replace(' ','-')}`}>{signal.signal}</span></h2><p>NIFTY {money(signal.price)} · Decision {time(signal.as_of)} · ATM {atm||'Unavailable'}</p></div><button aria-label="Close option dialog" onClick={onClose}><X size={20}/></button></div>
 <div className="dialog-tabs" role="tablist" aria-label="Option analysis"><button role="tab" aria-selected={tab==='chart'} className={tab==='chart'?'chosen':''} onClick={()=>setTab('chart')}><ChartCandlestick size={16}/>Premium Chart</button><button role="tab" aria-selected={tab==='pnl'} className={tab==='pnl'?'chosen':''} onClick={()=>setTab('pnl')}><ReceiptText size={16}/>Profit &amp; Loss</button></div>
 <div className="dialog-content">{tab==='chart'?<><div className="contract-controls"><div className="mode-switch">{(['CALL','PUT'] as const).map(v=><button key={v} className={side===v?`chosen ${v.toLowerCase()}`:''} onClick={()=>setSide(v)}>{v}</button>)}</div><div className="strike-buttons">{[-2,-1,0,1,2].map(n=><button key={n} className={offset===n?'chosen':''} onClick={()=>setOffset(n)}><small>{n<0?`ITM ${n}`:n>0?`OTM +${n}`:'ATM'}</small><b>{atm+n*50*(side==='CALL'?1:-1)}</b></button>)}</div><span className="hint">Expiry {quotes?.expiry_date||'not available'} · {quotes?.total_candles||0} completed minutes</span></div>
 <div className="chart-range-controls"><div className="mode-switch"><button className={chartRange==='all'?'chosen':''} onClick={()=>setChartRange('all')}>All sessions</button><button className={chartRange==='signal'?'chosen':''} onClick={()=>setChartRange('signal')}>Focus signal</button></div><span className="hint">{quotes?.window_start&&quotes?.window_end?`${quotes.window_start} to ${quotes.window_end}`:'Historical context'} · up to 2 trading sessions before and after; same expiry</span></div>
 {loading?<p role="status" className="empty">Loading real option candles…</p>:error?<p role="alert" className="error">{error}</p>:!candles.length?<p className="empty">No matching contract quotes available at this signal timestamp. No synthetic premiums are substituted.</p>:<div className="option-chart"><CandlestickChart candles={candles} fitAll={chartRange==='all'} selectedTimestamp={anchor} title={`NIFTY ${strike} ${side} · expiry ${quotes?.expiry_date}`}/></div>}
 <p className="hint">{quotes?.note} {complete?'Completed historical replay: subsequent option prices are available for retrospective inspection.':'Quotes are bounded by the replay clock; future candles are hidden.'}</p></>:<>
 <p className="hint">Selected contract: NIFTY {strike} {side} · expiry {quotes?.expiry_date||'unavailable'}. Original rule signal: {signal.signal}.</p>
 <PremiumRiskInputs value={settings} onChange={setSettings} entry={trade?.entry} disabled={busy}/><div className="toolbar"><button className="primary" disabled={!complete||!runId||!validRisk(settings)||busy||signal.signal==='NO TRADE'||loading||!quotes?.expiry_date} onClick={calculate}>{busy?'Calculating…':'Recalculate this trade'}</button><span className="hint">Isolated what-if; does not change the overall account. Uses the exact side, strike and expiry selected in Premium Chart.</span></div>
 {!complete&&<p className="hint">Complete replay before calculating future trade outcomes.</p>}{signal.signal==='NO TRADE'&&<p className="hint">This row did not emit a directional signal; no simulated position is assigned.</p>}{pnlError&&<p role="alert" className="error">{pnlError}</p>}
 {shown&&<p className="notice">Isolated scenario starts at ₹50,000. This balance is not your overall account balance.</p>}
 {loading?<p role="status" className="empty">Loading selected contract...</p>:!quotes?.expiry_date?<p className="empty">{error||'No matching chart contract is available; P&L cannot be calculated.'}</p>:trade&&shown?<section className="trade-result" data-testid="trade-pnl">
 <div className="trade-result-heading"><div><span className="eyebrow">ISOLATED TRADE RESULT</span><h3>NIFTY {trade.strike} {trade.side} · expiry {trade.expiry} · {shown.lot_size} units</h3><p className="hint">{scenario==='stop_first'?'Stop-first':'Target-first'} · {trade.ambiguous?'Ambiguous OHLC minute · ':''}TP {money(trade.target_amount)} / SL {money(trade.stop_amount)} per unit</p></div><span className={`exit-badge ${trade.reason.startsWith('SL')?'negative':trade.reason==='TP'?'positive':'neutral'}`}>{trade.reason.replaceAll('_',' ')}</span></div>
 <div className="trade-summary-grid">
 <article className={`trade-stat net-stat ${trade.net<0?'loss-card':trade.net>0?'gain-card':''}`}><span>Net P&amp;L</span><strong data-testid="net-pnl-value" className={`pnl-value ${trade.net<0?'negative':trade.net>0?'positive':'neutral'}`}>{money(trade.net)}</strong><small>After all estimated charges</small></article>
 <article className="trade-stat"><span>Gross P&amp;L</span><strong className={`pnl-value ${trade.gross<0?'negative':trade.gross>0?'positive':'neutral'}`}>{money(trade.gross)}</strong><small>Premium movement × {shown.lot_size} units</small></article>
 <article className="trade-stat"><span>Charges</span><strong className="pnl-value cost">{money(trade.fees)}</strong><small>Buy + sell costs | expand below</small></article>
 </div>
 <div className="execution-grid"><article><span>ENTRY | BUY</span><b className="pnl-value entry-value">{money(trade.entry)}</b><time>{time(trade.entry_time)}</time></article><article><span>EXIT | SELL</span><b className={`pnl-value ${trade.exit<trade.entry?'negative':trade.exit>trade.entry?'positive':'neutral'}`}>{money(trade.exit)}</b><time>{time(trade.exit_time)}</time></article></div>
 <div className="capital-grid"><div><span>Premium paid</span><b>{money(trade.entry*shown.lot_size)}</b></div><div><span>Sale proceeds</span><b>{money(trade.exit*shown.lot_size)}</b></div><div><span>Balance after trade</span><b className={`pnl-value ${trade.balance<shown.initial_capital?'negative':trade.balance>shown.initial_capital?'positive':'neutral'}`}>{money(trade.balance)}</b></div></div>
 <details className="trade-charges"><summary><span>Charges breakdown</span><b className="pnl-value cost">{money(trade.fees)}</b></summary><ChargesBreakdown trades={[trade]}/></details>
 </section>:<p className="empty">{current?`No completed trade: ${skip?.reason||current.halted?.reason||'This row was not an executed simulation trade.'}`:busy?'Calculating selected contract...':'No calculated result for this contract. Recalculate to retry.'}</p>}
 <p className="hint">Historical minute OHLC simulation. Execution tick order is unknown; estimated charges and no slippage. This calculation does not alter rule signals.</p></>}
 <details className="decision-detail"><summary>Exact rule decision and explanation</summary><pre>{JSON.stringify(signal,null,2)}</pre></details></div></div></div>,document.body);
}
