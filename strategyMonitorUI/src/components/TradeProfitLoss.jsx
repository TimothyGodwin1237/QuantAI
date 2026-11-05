import {useState,useEffect} from 'react';
import PremiumRiskInputs,{defaultRisk,validRisk} from './PremiumRiskInputs';
import {calculatePremiumTrade} from '../services/api';
import { marketTimestamp } from '../services/marketTime';
export const money = n => n == null ? 'Unavailable' : new Intl.NumberFormat('en-IN', {style:'currency',currency:'INR',maximumFractionDigits:2}).format(n);
const components = [['brokerage','Brokerage'],['exchange','Exchange charges'],['sebi','SEBI fees'],['gst','GST'],['stamp','Stamp duty'],['stt','STT']];
export function ChargesBreakdown({trades=[], title='Charges breakdown'}) {
  const sum = (side,key) => trades.reduce((n,t)=>n+Number(t.charges?.[side]?.[key] || 0),0);
  return <section className="my-4"><h3 className="font-semibold mb-2">{title}</h3><div className="overflow-x-auto"><table className="w-full text-sm text-right"><thead><tr>{['Charge','Buy','Sell','Total'].map(x=><th className="p-2 border-b border-slate-700" key={x}>{x}</th>)}</tr></thead><tbody>{[...components,['total','Total charges (unrounded components)']].map(([key,label])=><tr key={key}><th className="text-left p-2">{label}</th><td className="p-2">{money(sum('buy',key))}</td><td className="p-2">{money(sum('sell',key))}</td><td className="p-2">{money(sum('buy',key)+sum('sell',key))}</td></tr>)}</tbody></table></div><p className="text-xs text-slate-400">Estimated fee schedule supplied for this simulation. Per-trade ledger rounding can differ by a few paise from aggregate components.</p></section>;
}
function TradeResult({candle,result,scenario='stop_first'}) {
  if (!result) return <p className="p-6 text-slate-300">Complete replay and click Calculate premium results first. No simulated trade result is available yet.</p>;
  const current=result.scenarios.find(s=>s.ambiguity===scenario);
  const same = t => Date.parse(t)===Date.parse(candle.timestamp);
  const trade=current?.trades.find(t=>same(t.signal_time));
  if (!trade) {
    const skip=current?.skipped.find(t=>same(t.timestamp));
    const unresolved=current?.halted && same(current.halted.signal.timestamp);
    return <p className="p-6 text-amber-200">No completed trade: {skip?.reason || (unresolved ? current.halted.reason : current?.halted ? 'Account simulation halted before this signal could be evaluated.' : 'This candle did not produce an executed simulation trade.')} No P&amp;L is assigned.</p>;
  }
  return <div className="p-5" data-testid="trade-pnl">
    <h3 className="text-lg font-semibold">NIFTY {trade.strike} {trade.side} · expiry {trade.expiry}</h3>
    <p className="text-sm text-slate-400 my-2">Actual simulated ATM contract, independent of chart strike selection. {scenario==='stop_first'?'Stop-first':'Target-first'} scenario · {result.lot_size} units · {trade.reason}{trade.ambiguous?' · ambiguous OHLC minute':''}</p>
    <div className="grid sm:grid-cols-2 gap-2 text-sm">
      <span>Entry: {marketTimestamp(trade.entry_time)} · {money(trade.entry)}</span><span>Exit bar: {marketTimestamp(trade.exit_time)} · {money(trade.exit)}</span>
      <span>Premium paid: {money(trade.entry*result.lot_size)}</span><span>Sale proceeds: {money(trade.exit*result.lot_size)}</span>
      <strong>Gross P&amp;L: {money(trade.gross)}</strong><span>Ledger charges: {money(trade.fees)}</span>
      <strong className={trade.net>=0?'text-emerald-400':'text-rose-400'}>Net P&amp;L: {money(trade.net)}</strong><span>Balance after trade: {money(trade.balance)}</span>
    </div>
    <ChargesBreakdown trades={[trade]} />
    <p className="text-xs text-slate-400">Historical OHLC simulation; exit time identifies the minute bar, not a known execution tick. Slippage excluded.</p>
  </div>;
}

export default function TradeProfitLoss({candle,result,scenario='stop_first'}) {
  const [settings,setSettings]=useState(result?.settings || defaultRisk);
  const [local,setLocal]=useState(null),[error,setError]=useState(null),[request,setRequest]=useState(null),[loading,setLoading]=useState(false);
  useEffect(()=>{setLocal(null);setError(null);setSettings(result?.settings || defaultRisk);setRequest(null);setLoading(false);},[candle.timestamp,result]);
  useEffect(()=>{
    if(!request)return;
    const controller=new AbortController();setLoading(true);setError(null);
    calculatePremiumTrade(candle,request,controller.signal).then(r=>{if(!controller.signal.aborted)setLocal(r);}).catch(e=>{if(!controller.signal.aborted)setError(e.message);}).finally(()=>{if(!controller.signal.aborted)setLoading(false);});
    return ()=>controller.abort();
  },[request,candle]);
  const shown=local || result;
  const trade=shown?.scenarios.find(s=>s.ambiguity===scenario)?.trades.find(t=>Date.parse(t.signal_time)===Date.parse(candle.timestamp));
  return <>
    <div className="px-5 pt-3">
      <PremiumRiskInputs value={settings} onChange={setSettings} entry={trade?.entry} disabled={loading}/>
      <button className="px-4 py-2 rounded bg-cyan-700 disabled:opacity-40" disabled={loading || !validRisk(settings) || !['CALL','PUT'].includes(candle.ai_signal)} onClick={()=>setRequest({...settings})}>{loading?'Calculating?':'Recalculate this trade'}</button>
      <p className="mt-2 text-xs text-slate-400">Single-trade what-if only; does not change the overall account. Apply settings in the overall panel to recalculate position overlap and monthly balances.</p>
      {error && <p role="alert" className="text-rose-400">{error}</p>}
      {shown && <p className="text-sm mt-2">Displayed TP {shown.target ?? 10} / SL {shown.stop ?? 5} ({shown.settings?.mode==='percent'?'% of entry':'rupees per unit'}).</p>}
      {local && <p className="text-amber-300 text-sm">Isolated scenario starts with ?50,000; the balance below is not your overall account balance.</p>}
    </div>
    <TradeResult candle={candle} result={shown} scenario={scenario}/>
  </>;
}
