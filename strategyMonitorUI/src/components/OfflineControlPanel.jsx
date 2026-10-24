export default function OfflineControlPanel({ fromDate, setFromDate, toDate, setToDate, speed,
  setSpeed, onPlay, onPause, onReset, status, connected, replay, models = [], modelId, setModelId, refreshModels, modelError }) {
  const locked = ['preparing', 'playing', 'paused', 'resetting'].includes(status.state);
  const validRange = fromDate && toDate && fromDate <= toDate;
  const selectedModel = replay?.model || models.find(model => model.id === modelId);
  const precisionFirst = selectedModel?.policy_profile === 'precision_first';
  const precision = value => Number.isFinite(value) ? `${(value * 100).toFixed(1)}%` : 'not reported';
  const score = value => Number.isFinite(value) ? value.toFixed(2) : 'not reported';
  const support = split => {
    const resolved = selectedModel?.[`${split}_resolved_signal_count`];
    const total = selectedModel?.[`${split}_signal_count`];
    return ` (${Number.isFinite(resolved) ? resolved : 'unknown'} resolved / ${Number.isFinite(total) ? total : 'unknown'} total signals)`;
  };
  const resolvedPrecision = (Number.isFinite(selectedModel?.validation_resolved_precision) || Number.isFinite(selectedModel?.test_resolved_precision)) &&
    <p className="text-sm text-slate-400 mt-2">Measured resolved precision:
      {' '}validation {precision(selectedModel.validation_resolved_precision)}
      {support('validation')};
      {' '}test {precision(selectedModel.test_resolved_precision)}
      {support('test')}.
    </p>;
  const strictPrecision = (Number.isFinite(selectedModel?.validation_strict_precision) || Number.isFinite(selectedModel?.test_strict_precision)) &&
    <p className={`${precisionFirst ? 'text-sm text-slate-200' : 'text-xs text-slate-400'} mt-2`}>Correct signals / all signals (including unresolved):
      {' '}validation {precision(selectedModel.validation_strict_precision)};
      {' '}test {precision(selectedModel.test_strict_precision)}.
    </p>;
  const input = 'bg-slate-950 border border-slate-700 rounded-lg p-2 text-white disabled:opacity-50';
  const button = 'rounded-lg px-4 py-2 font-semibold disabled:opacity-40 disabled:cursor-not-allowed';
  return <section className="bg-slate-900 border border-slate-800 rounded-2xl p-5 mb-5">
    <h2 className="text-lg font-bold mb-1">NIFTY pipeline replay</h2>
    <p className="text-sm text-slate-400 mb-4">Historical 1-minute candles | up to 366 calendar days | dates in Asia/Kolkata | signals generated as candles are processed</p>
    <form onSubmit={e => { e.preventDefault(); onPlay(); }} className="flex flex-wrap items-end gap-4">
      <label className="grid gap-1 text-sm min-w-0">Entry AI model
        <select aria-label="Entry AI model" className={`${input} max-w-full sm:max-w-96`} value={modelId} onChange={e => setModelId(e.target.value)} disabled={locked} required>
          {!models.length && <option value="">No available models</option>}
          {models.map(model => <option key={model.id} value={model.id}>{model.id}{model.deployment_eligible === false ? ' (diagnostic)' : ''}</option>)}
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
        disabled={!connected || !modelId || !!modelError || !validRange || ['playing', 'preparing', 'resetting'].includes(status.state)}>{status.state === 'paused' ? 'Resume' : 'Play'}</button>
      <button className={`${button} bg-amber-400 text-slate-950`} type="button" onClick={onPause}
        disabled={!connected || !['playing', 'preparing'].includes(status.state)}>Pause</button>
      <button className={`${button} bg-slate-700`} type="button" onClick={onReset} disabled={!connected || status.state === 'resetting'}>Reset</button>
    </form>
    {modelError && <p role="alert" className="text-rose-300 mt-3">Could not load models: {modelError}. Check that the API is running the latest code, then refresh models.</p>}
    {selectedModel?.policy_profile === 'active_moves' && <p className="text-sm text-cyan-300 mt-3">
      Active movement model | Target: 2–3 signals per trading session on average, without forcing daily trades.
      {Number.isFinite(selectedModel.test_signals_per_session) && ` Evaluated test average: ${selectedModel.test_signals_per_session.toFixed(2)} per session.`}
      {' '}Confirmed price action determines direction; the models can veto weak setups. Reversals use a separate cooldown.
    </p>}
    {precisionFirst && <p className="text-sm text-cyan-300 mt-3">
      Precision-first model | No daily trade minimum. Acceptance target: at least 80% correct signals on validation and test.
      {Number.isFinite(selectedModel.test_signals_per_session) && ` Evaluated test average: ${selectedModel.test_signals_per_session.toFixed(2)} per session.`}
    </p>}
    {precisionFirst && selectedModel.policy && <p className="text-xs text-slate-400 mt-2">
      Confidence filters: MOVE ≥ {score(selectedModel.policy.move_threshold)}
      {' | '}CALL ≥ {score(selectedModel.policy.call_threshold)}
      {' | '}PUT ≥ {score(selectedModel.policy.put_threshold)}
      {' | '}Direction gap ≥ {score(selectedModel.policy.minimum_direction_margin)}.
      {' '}Model confidence scores are not measured win probabilities.
    </p>}
    {replay?.calendar?.previous_trading_date && <p className="text-sm text-slate-400 mt-3">
      Previous trading session: <span className="text-slate-200">{replay.calendar.previous_trading_date}</span>
      {' | '}{replay.calendar.warmup_sessions} sessions / {replay.warmup_candles?.toLocaleString()} candles loaded for feature history.
    </p>}
    {selectedModel?.deployment_eligible === false && <p role="status" className="text-sm text-amber-300 mt-3">
      Diagnostic model: this model has not passed all acceptance checks for {precisionFirst ? 'precision and sample support' : 'precision, sample support, and trade frequency'}. Replay signals are for evaluation.
    </p>}
    {precisionFirst ? <>{strictPrecision}{resolvedPrecision}</> : <>{resolvedPrecision}{strictPrecision}</>}
    <div className="flex flex-wrap justify-between mt-4 text-sm text-slate-400" aria-live="polite">
      <span>{status.state} | {(status.processed || 0).toLocaleString()} / {(status.total || 0).toLocaleString()} candles</span>
      <span>1x = one candle per minute. Max Speed runs as fast as processing allows.</span>
    </div>
    <progress aria-label="Replay progress" className="w-full mt-2 accent-emerald-500" max={Math.max(status.total || 0, 1)} value={status.processed || 0} />
  </section>;
}
