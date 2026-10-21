export default function OfflineControlPanel({ fromDate, setFromDate, toDate, setToDate, speed,
  setSpeed, onPlay, onPause, onStop, status, connected, models = [], modelId, setModelId, refreshModels, modelError }) {
  const locked = ['preparing', 'playing', 'paused'].includes(status.state);
  const input = 'bg-slate-950 border border-slate-700 rounded-lg p-2 text-white disabled:opacity-50';
  const button = 'rounded-lg px-4 py-2 font-semibold disabled:opacity-40 disabled:cursor-not-allowed';
  return <section className="bg-slate-900 border border-slate-800 rounded-2xl p-5 mb-5">
    <h2 className="text-lg font-bold mb-1">NIFTY pipeline replay</h2>
    <p className="text-sm text-slate-400 mb-4">Historical 1-minute candles | dates in Asia/Kolkata | signals generated as candles are processed</p>
    <form onSubmit={e => { e.preventDefault(); onPlay(); }} className="flex flex-wrap items-end gap-4">
      <label className="grid gap-1 text-sm min-w-0">Entry AI model
        <select aria-label="Entry AI model" className={`${input} max-w-full sm:max-w-96`} value={modelId} onChange={e => setModelId(e.target.value)} disabled={locked} required>
          {!models.length && <option value="">No available models</option>}
          {models.map(model => <option key={model.id} value={model.id}>{model.id}</option>)}
        </select>
      </label>
      <button type="button" className={`${button} bg-slate-700`} disabled={locked} onClick={refreshModels}>Refresh models</button>
      <label className="grid gap-1 text-sm">From date<input aria-label="From date" className={input} type="date" value={fromDate}
        onChange={e => setFromDate(e.target.value)} disabled={locked} required /></label>
      <label className="grid gap-1 text-sm">To date<input aria-label="To date" className={input} type="date" value={toDate} min={fromDate}
        onChange={e => setToDate(e.target.value)} disabled={locked} required /></label>
      <label className="grid gap-1 text-sm">Fast-forward speed<select aria-label="Fast-forward speed" className={input} value={speed}
        onChange={e => setSpeed(e.target.value === 'max' ? 'max' : Number(e.target.value))}>
        {[1, 5, 10, 50].map(value => <option key={value} value={value}>{value}x</option>)}<option value="max">Max Speed</option>
      </select></label>
      <button className={`${button} bg-emerald-500 text-slate-950`} type="submit"
        disabled={!connected || !modelId || !!modelError || ['playing', 'preparing'].includes(status.state)}>{status.state === 'paused' ? 'Resume' : 'Play'}</button>
      <button className={`${button} bg-amber-400 text-slate-950`} type="button" onClick={onPause}
        disabled={!connected || !['playing', 'preparing'].includes(status.state)}>Pause</button>
      <button className={`${button} bg-slate-700`} type="button" onClick={onStop} disabled={!connected}>Reset / Stop</button>
    </form>
    {modelError && <p role="alert" className="text-rose-300 mt-3">Could not load models: {modelError}. Check that the API is running the latest code, then refresh models.</p>}
    <div className="flex flex-wrap justify-between mt-4 text-sm text-slate-400" aria-live="polite">
      <span>{status.state} | {(status.processed || 0).toLocaleString()} / {(status.total || 0).toLocaleString()} candles</span>
      <span>1x = one candle per minute. Max Speed runs as fast as processing allows.</span>
    </div>
    <progress className="w-full mt-2 accent-emerald-500" max={Math.max(status.total || 0, 1)} value={status.processed || 0} />
  </section>;
}
