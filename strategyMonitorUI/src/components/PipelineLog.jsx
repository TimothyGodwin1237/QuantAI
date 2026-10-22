import { useEffect, useState } from 'react';
import { DETAILED_TRACE_LIMIT } from '../services/candleHistory';

function PipelineEntry({ candle: c, onSelectCandle, expansion }) {
  const signal = c.pipeline_trace?.final_signal ?? c.ai_signal ?? 'NO_TRADE';
  const [expanded, setExpanded] = useState(expansion?.expanded ?? (signal === 'CALL' || signal === 'PUT'));
  useEffect(() => { if (expansion) setExpanded(expansion.expanded); }, [expansion]);
  const color = signal === 'CALL' ? 'bg-emerald-950 text-emerald-300 border-emerald-700'
    : signal === 'PUT' ? 'bg-rose-950 text-rose-300 border-rose-700'
      : 'bg-slate-800 text-slate-300 border-slate-600';
  const move = c.pipeline_trace?.stage1?.output?.[0] ?? c.move_score;
  const call = c.pipeline_trace?.stage2?.output?.[0] ?? c.call_score;
  const evaluated = Number.isFinite(move) && Number.isFinite(call);
  const missing = c.pipeline_trace?.feature_generation?.non_finite_features || [];
  const score = value => Number.isFinite(value) ? value.toFixed(4) : 'N/A';
  return <article className="border-b-2 border-slate-700 py-3 last:border-0">
    <details open={expanded} onToggle={e => setExpanded(e.currentTarget.open)}>
      <summary className="cursor-pointer py-2 text-sm font-mono rounded focus-visible:outline focus-visible:outline-emerald-400">
        <span className="text-emerald-300">Input data - {new Date(c.timestamp).toLocaleString('en-IN', { timeZone: 'Asia/Kolkata' })} IST</span>
        <span className={`inline-block border rounded px-2 py-1 mx-3 font-bold ${color}`}>{evaluated ? signal : 'NOT EVALUATED'}</span>
        {evaluated ? <span className="inline-flex flex-wrap gap-3 text-xs">
          <span className="text-sky-300">MOVE {score(move)}</span>
          <span className="text-emerald-300">CALL {score(call)}</span>
          <span className="text-rose-300">PUT {score(Number.isFinite(call) ? 1 - call : null)}</span>
        </span> : <span className="text-amber-300 text-xs">{missing.length ? `Feature warm-up / missing data (${missing.length} features)` : 'Outside eligible session or required data unavailable'}</span>}
        <button type="button" className="ml-3 text-sky-300 underline" onClick={e => { e.preventDefault(); e.stopPropagation(); onSelectCandle?.(c); }}>View on chart</button>
      </summary>
      {!evaluated && <p className="text-xs text-amber-300 my-2">Python skipped inference for this candle; NO_TRADE is a fallback, not a model prediction. {missing.length > 0 && `Unavailable features: ${missing.join(', ')}.`}</p>}
      <pre className="mt-3 text-xs text-slate-300 whitespace-pre-wrap break-words">{c.pipeline_trace ? JSON.stringify(c.pipeline_trace, null, 2)
        : c.trace_retention === 'expired' ? `Detailed NO_TRADE trace retained only for the latest ${DETAILED_TRACE_LIMIT.toLocaleString()} results. Candle, scores, and final decision remain available.`
          : 'Python execution trace unavailable for this result. Restart the API and start a new replay.'}</pre>
    </details>
  </article>;
}

export default function PipelineLog({ candles, onSelectCandle }) {
  const [open, setOpen] = useState(false);
  const [page, setPage] = useState(null);
  const [filter, setFilter] = useState('ALL');
  const [expansion, setExpansion] = useState(null);
  const signalOf = c => c.pipeline_trace?.final_signal ?? c.ai_signal;
  const counts = candles.reduce((out, c) => { const signal = signalOf(c); if (signal in out) out[signal]++; return out; }, { CALL: 0, PUT: 0 });
  const signals = candles.filter(c => ['CALL', 'PUT'].includes(signalOf(c)));
  const visible = filter === 'ALL' ? candles : filter === 'SIGNALS' ? signals : signals.filter(c => signalOf(c) === filter);
  const lastPage = Math.max(0, Math.ceil(visible.length / 50) - 1);
  const current = page === null ? lastPage : Math.min(page, lastPage);
  return <details className="mb-4 border border-slate-700 rounded-xl bg-slate-950" onToggle={e => { if (e.target === e.currentTarget) setOpen(e.currentTarget.open); }}>
    <summary className="cursor-pointer p-4 font-semibold">Pipeline output JSON <span className="text-slate-400">({candles.length.toLocaleString()} results)</span></summary>
    {open && <div className="px-4 pb-4">
      <p className="text-sm text-slate-400 mb-3">Python execution trace: model-input features, Stage 1 output, Stage 2 output, and policy decision. Arrays show this candle's slice of the native outputs. Skipped stages are marked explicitly.</p>
      <p className="text-xs text-slate-400 mb-3">Detailed traces are retained for all CALL / PUT signals and the latest {DETAILED_TRACE_LIMIT.toLocaleString()} results. All candle prices, scores, and signals remain in the chart, table, and CSV.</p>
      <div className="flex gap-4 items-center mb-3 text-sm">
        <button className="px-3 py-2 rounded bg-slate-800 hover:bg-slate-700" onClick={() => setExpansion({ expanded: true })}>Expand all</button>
        <button className="px-3 py-2 rounded bg-slate-800 hover:bg-slate-700" onClick={() => setExpansion({ expanded: false })}>Collapse all</button>
        <span className="text-emerald-300">CALL {counts.CALL}</span><span className="text-rose-300">PUT {counts.PUT}</span>
        <label>Show <select aria-label="Pipeline signal filter" value={filter} onChange={e => { setFilter(e.target.value); setPage(null); }} className="bg-slate-800 p-2 rounded">
          <option value="ALL">All pipeline results</option><option value="SIGNALS">CALL / PUT only</option>
          <option value="CALL">CALL only</option><option value="PUT">PUT only</option>
        </select></label>
      </div>
      {filter === 'ALL' && <section className="border border-slate-600 rounded-lg p-3 mb-4" aria-label="CALL and PUT signals across replay">
        <h3 className="font-semibold mb-2">CALL / PUT signals across the entire replay ({signals.length})</h3>
        <p className="text-xs text-slate-400 mb-2">Signals stay here even when the chronological log advances to another page.</p>
        <div className="max-h-[480px] overflow-auto">
          {!signals.length && <p className="text-slate-400 text-sm">No CALL or PUT has passed the model policy yet.</p>}
          {signals.map(c => <PipelineEntry key={c.timestamp} candle={c} onSelectCandle={onSelectCandle} expansion={expansion} />)}
        </div>
      </section>}
      <h3 className="font-semibold mb-2">Chronological pipeline log</h3>
      <div className="flex gap-4 items-center mb-3 text-sm">
        <button disabled={current === 0} className="disabled:opacity-40" onClick={() => setPage(current - 1)}>Earlier results</button>
        <span>Page {current + 1} / {lastPage + 1}</span>
        <button disabled={current === lastPage} className="disabled:opacity-40" onClick={() => setPage(current + 1)}>Later results</button>
        <button className="text-emerald-400" onClick={() => setPage(null)}>{page === null ? 'Following latest' : 'Follow latest output'}</button>
      </div>
      <div className="max-h-[480px] overflow-auto" data-testid="pipeline-log">
        {!candles.length && <p className="text-slate-500">Waiting for pipeline output.</p>}
        {!!candles.length && !visible.length && <p className="text-slate-400">No CALL or PUT signals generated so far.</p>}
        {visible.slice(current * 50, current * 50 + 50).map(c => <PipelineEntry key={c.timestamp} candle={c} onSelectCandle={onSelectCandle} expansion={expansion} />)}
      </div>
    </div>}
  </details>;
}
