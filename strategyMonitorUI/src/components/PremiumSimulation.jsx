import { useState } from 'react';
import PremiumRiskInputs, {defaultRisk,validRisk} from './PremiumRiskInputs';
import { ChargesBreakdown } from './TradeProfitLoss';
import { marketTimestamp } from '../services/marketTime';
const money = n => n == null ? 'Unavailable' : new Intl.NumberFormat('en-IN',{style:'currency',currency:'INR',maximumFractionDigits:2}).format(n);
export default function PremiumSimulation({premium,status,connected,onCalculate,onSelectCandle,scenario,setScenario}) {
  const [settings,setSettings]=useState(defaultRisk);
  const result=premium?.result, current=result?.scenarios.find(s=>s.ambiguity===scenario);
  function download() {
    const url=URL.createObjectURL(new Blob([JSON.stringify(result,null,2)],{type:'application/json'}));
    const a=document.createElement('a');a.href=url;a.download=`premium_${result.range.from_date}_${result.range.to_date}.json`;a.click();URL.revokeObjectURL(url);
  }
  return <details className="mb-5 rounded-xl border border-slate-700 bg-slate-900 p-4" open>
    <summary className="cursor-pointer font-semibold text-cyan-300">ATM option account simulation · ₹50,000 · 1 lot · configurable TP / SL</summary>
    <PremiumRiskInputs value={settings} onChange={setSettings} disabled={premium?.state==='loading'} />
    <div className="flex flex-wrap items-center gap-3 mt-4">
      <button className="rounded-lg bg-cyan-700 px-4 py-2 disabled:opacity-40" disabled={!validRisk(settings) || !connected || status.state!=='complete' || !status.capabilities?.premium_simulation || premium?.state==='loading'} onClick={()=>onCalculate(settings)}>Calculate premium results</button>
      <span className="text-sm text-slate-400">Complete a 2026 replay first. Uses that replay’s model and signals.</span>
      {premium?.state==='loading' && <span role="status">Calculating {premium.processed}/{premium.total} signals…</span>}
      {premium?.state==='error' && <p role="alert" className="text-rose-400">{premium.message}</p>}
    </div>
    {connected && status.state==='complete' && !status.capabilities?.premium_simulation && <p role="alert" className="text-amber-300 mt-2">The connected API is outdated. Restart Strategy Monitor API, reconnect and replay before calculating.</p>}
    {result && <>
      <p className="text-sm text-cyan-300 mt-3">Displayed result: TP {result.target ?? 10}{result.settings?.mode==='percent'?'%':' rupees'} / SL {result.stop ?? 5}{result.settings?.mode==='percent'?'%':' rupees'}. Change inputs and calculate again to update all trades and monthly balances.</p>
      <div className="flex flex-wrap gap-4 items-center my-4">
        <label>Ambiguous minute: <select aria-label="Ambiguous minute assumption" className="bg-slate-800 rounded p-2" value={scenario} onChange={e=>setScenario(e.target.value)}><option value="stop_first">Stop first (conservative)</option><option value="target_first">Target first (sensitivity)</option></select></label>
        <strong>Ending balance: {money(current.ending_balance)}</strong>
        <button className="underline text-cyan-300" onClick={download}>Download full report</button>
      </div>
      <p className="text-sm text-slate-400 mb-3">{result.range.from_date} – {result.range.to_date} · {result.signals} AI signals · {current.trades.length} completed trades · {current.skipped.length} skipped · {result.lot_size} units/lot. Gross is before charges; net uses your supplied fee estimate. No slippage included.</p>
      {current.halted && <p role="alert" className="p-3 bg-amber-950 text-amber-200 mb-3">Incomplete account: {current.halted.reason} at {marketTimestamp(current.halted.signal.timestamp)}. A held contract could not be resolved. Subsequent balances are unavailable; partial trades are retained below.</p>}
      <div className="overflow-x-auto"><table className="w-full text-sm text-right"><thead><tr>{['Month','Trades','TP','SL','Timed exit','Ambiguous','Gross P&L','Charges','Net P&L','Closing balance'].map(h=><th className="p-2 border-b border-slate-700" key={h}>{h}</th>)}</tr></thead><tbody>{current.monthly.map(m=><tr key={m.month}>{[m.month+(m.incomplete?' (partial)':''),m.trades,m.tp,m.sl,m.time_exits,m.ambiguous,money(m.gross),money(m.fees),money(m.net),money(m.closing)].map((v,i)=><td key={i} className="p-2 border-b border-slate-800 whitespace-nowrap">{v}</td>)}</tr>)}</tbody></table></div>
      <div className="my-4 flex flex-wrap gap-5"><strong>Overall gross P&amp;L: {money(current.trades.reduce((n,t)=>n+t.gross,0))}</strong><span>Total ledger charges: {money(current.trades.reduce((n,t)=>n+t.fees,0))}</span><strong>Overall net P&amp;L: {money(current.trades.reduce((n,t)=>n+t.net,0))}</strong></div>
      <details className="my-4"><summary className="cursor-pointer">Overall charges breakdown (completed trades)</summary><ChargesBreakdown trades={current.trades} title="Buy / sell fee totals" /></details>
      <details className="mt-4"><summary className="cursor-pointer">Trade ledger ({current.trades.length}) — click a trade to locate its signal</summary><div className="max-h-80 overflow-auto"><table className="w-full text-sm text-right"><thead><tr>{['Signal (IST)','Side','Strike / expiry','Buy','Sell','Exit','Net','Balance'].map(h=><th key={h} className="p-2">{h}</th>)}</tr></thead><tbody>{current.trades.map(t=><tr key={t.signal_time} className="hover:bg-slate-800"><td className="p-2"><button className="text-cyan-300 underline" onClick={()=>onSelectCandle({timestamp:t.signal_time})}>{marketTimestamp(t.signal_time)}</button></td>{[t.side,`${t.strike} / ${t.expiry}`,money(t.entry),money(t.exit),t.reason+(t.ambiguous?' *':''),money(t.net),money(t.balance)].map((v,i)=><td key={i} className="p-2 whitespace-nowrap">{v}</td>)}</tr>)}</tbody></table></div></details>
      <details className="mt-3 text-sm text-slate-400"><summary className="cursor-pointer">Assumptions, fee rates and skipped signals</summary><ul className="list-disc pl-5">{result.assumptions.map(a=><li key={a}>{a}</li>)}</ul><pre className="max-h-40 overflow-auto mt-2">{JSON.stringify(current.skipped,null,2)}</pre>{result.sources.map(s=><a key={s} className="block underline" href={s} target="_blank" rel="noreferrer">{s}</a>)}</details>
    </>}
  </details>;
}
