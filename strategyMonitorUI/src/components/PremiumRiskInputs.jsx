export const defaultRisk = {mode:'amount',target:10,stop:5};
export function validRisk(r) {
  return ['amount','percent'].includes(r.mode) && Number.isFinite(Number(r.target)) && Number(r.target)>0
    && Number.isFinite(Number(r.stop)) && Number(r.stop)>0 && (r.mode!=='percent' || Number(r.stop)<100);
}
export default function PremiumRiskInputs({value,onChange,entry,disabled=false}) {
  const price=Number(entry), known=Number.isFinite(price)&&price>0;
  const amount=n=>value.mode==='percent'?price*Number(n)/100:Number(n);
  const fmt=n=>Number.isFinite(n)?`₹${n.toFixed(2)}`:'—';
  return <fieldset disabled={disabled} className="my-3 p-3 rounded-lg border border-slate-700">
    <legend className="text-sm text-slate-300">Premium target / stop-loss (per unit)</legend>
    <div className="flex flex-wrap gap-4 items-end">
      <label>Units <select aria-label="TP/SL units" className="block bg-slate-800 p-2 rounded" value={value.mode} onChange={e=>onChange({...value,mode:e.target.value})}><option value="amount">₹ amount</option><option value="percent">Percentage (%)</option></select></label>
      {[['target','Take profit'],['stop','Stop loss']].map(([key,label])=><label key={key}>{label} ({value.mode==='percent'?'%':'₹'})<input aria-label={label} type="number" min="0.01" step="any" className="block w-28 bg-slate-800 p-2 rounded" value={value[key]} onChange={e=>onChange({...value,[key]:e.target.value})}/>
        {value.mode==='percent' && <span className="text-xs text-cyan-300">{known?`${fmt(amount(value[key]))} premium ${key==='target'?'gain':'loss'}`:`${value[key] || 0}% of each entry premium`}</span>}</label>)}
    </div>
    {known && <p className="mt-2 text-sm text-slate-400">Entry {fmt(price)} → TP price {fmt(price+amount(value.target))} · SL price {fmt(Math.max(0,price-amount(value.stop)))}.</p>}
    {!known && <p className="mt-2 text-xs text-slate-400">Percentages use each trade’s actual entry price. Example at ₹100: TP ₹{Number(value.target || 0).toFixed(2)}, SL ₹{Number(value.stop || 0).toFixed(2)} premium change. Amounts are changes, not absolute exit prices.</p>}
    {!validRisk(value) && <p role="alert" className="text-rose-400">Enter positive TP and SL; percentage SL must be below 100%.</p>}
  </fieldset>;
}
