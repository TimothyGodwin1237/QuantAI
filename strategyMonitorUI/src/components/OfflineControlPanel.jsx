import React from 'react';
import { 
  Play, 
  Pause, 
  RotateCcw, 
  RefreshCw, 
  Calendar, 
  Cpu, 
  FastForward, 
  Sparkles, 
  Clock, 
  CheckCircle2, 
  AlertCircle,
  Activity,
  Layers,
  Sliders,
  ShieldCheck,
  TrendingUp,
  Info
} from 'lucide-react';

export default function OfflineControlPanel({
  fromDate,
  setFromDate,
  toDate,
  setToDate,
  speed,
  setSpeed,
  onPlay,
  onPause,
  onReset,
  status,
  connected,
  replay,
  models = [],
  modelId,
  setModelId,
  refreshModels,
  modelError
}) {
  const locked = ['preparing', 'playing', 'paused', 'resetting'].includes(status.state);
  const validRange = fromDate && toDate && fromDate <= toDate;
  const selectedModel = (locked && replay?.model) || models.find(model => model.id === modelId);
  const supported = selectedModel?.supported_replay || (selectedModel?.offline_only
    ? { from_date: `${selectedModel.evaluation_year}-01-01`, to_date: `${selectedModel.evaluation_year}-12-31` } : null);
  const researchRangeValid = !supported || (fromDate >= supported.from_date && toDate <= supported.to_date);
  const precisionFirst = selectedModel?.policy_profile === 'precision_first';
  const selectionLabel = selectedModel?.offline_only ? `policy selection (${selectedModel.evaluation_year - 1} H2)` : 'validation';
  const evaluationLabel = selectedModel?.offline_only ? `historical evaluation (${selectedModel.evaluation_year})` : 'test';
  const precision = value => Number.isFinite(value) ? `${(value * 100).toFixed(1)}%` : 'not reported';
  const score = value => Number.isFinite(value) ? value.toFixed(2) : 'not reported';
  const support = split => {
    const resolved = selectedModel?.[`${split}_resolved_signal_count`];
    const total = selectedModel?.[`${split}_signal_count`];
    return ` (${Number.isFinite(resolved) ? resolved : 'unknown'} resolved / ${Number.isFinite(total) ? total : 'unknown'} total signals)`;
  };
  const resolvedPrecision = (Number.isFinite(selectedModel?.validation_resolved_precision) || Number.isFinite(selectedModel?.test_resolved_precision)) &&
    <p className="text-sm text-slate-400 mt-2">Measured resolved precision:
      {' '}{selectionLabel} {precision(selectedModel.validation_resolved_precision)}
      {support('validation')};
      {' '}{evaluationLabel} {precision(selectedModel.test_resolved_precision)}
      {support('test')}.
    </p>;
  const strictPrecision = (Number.isFinite(selectedModel?.validation_strict_precision) || Number.isFinite(selectedModel?.test_strict_precision)) &&
    <p className={`${precisionFirst ? 'text-sm text-slate-200' : 'text-xs text-slate-400'} mt-2`}>Correct signals / all signals (including unresolved):
      {' '}{selectionLabel} {precision(selectedModel.validation_strict_precision)};
      {' '}{evaluationLabel} {precision(selectedModel.test_strict_precision)}.
    </p>;

  // Progress computation
  const totalCandles = status.total || 0;
  const processedCandles = status.processed || 0;
  const progressPercent = totalCandles > 0 ? Math.min(100, Math.round((processedCandles / totalCandles) * 100)) : 0;

  // Status badge helper
  const renderStatusBadge = () => {
    switch (status.state) {
      case 'playing':
        return (
          <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-emerald-500/15 border border-emerald-500/40 text-emerald-400 text-xs font-mono font-bold tracking-wider uppercase shadow-[0_0_12px_rgba(16,185,129,0.25)]">
            <span className="w-2 h-2 rounded-full bg-emerald-400 animate-ping"></span>
            PLAYING
          </span>
        );
      case 'paused':
        return (
          <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-amber-500/15 border border-amber-500/40 text-amber-300 text-xs font-mono font-bold tracking-wider uppercase">
            <span className="w-2 h-2 rounded-full bg-amber-400"></span>
            PAUSED
          </span>
        );
      case 'complete':
        return (
          <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-cyan-500/15 border border-cyan-500/40 text-cyan-300 text-xs font-mono font-bold tracking-wider uppercase shadow-[0_0_12px_rgba(6,182,212,0.25)]">
            <CheckCircle2 className="w-3.5 h-3.5 text-cyan-400" />
            COMPLETE
          </span>
        );
      case 'preparing':
        return (
          <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-purple-500/15 border border-purple-500/40 text-purple-300 text-xs font-mono font-bold tracking-wider uppercase">
            <Sparkles className="w-3.5 h-3.5 animate-spin text-purple-400" />
            PREPARING
          </span>
        );
      case 'resetting':
        return (
          <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-slate-800 border border-slate-700 text-slate-400 text-xs font-mono font-bold tracking-wider uppercase">
            <RotateCcw className="w-3 h-3 animate-spin text-slate-400" />
            RESETTING
          </span>
        );
      default:
        return (
          <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-slate-800/80 border border-slate-700/80 text-slate-400 text-xs font-mono font-medium tracking-wider uppercase">
            <Clock className="w-3 h-3 text-slate-500" />
            IDLE
          </span>
        );
    }
  };

  return (
    <section className="relative bg-gradient-to-b from-[#0D1526]/95 via-[#0A0F1E]/95 to-[#070B14]/95 border border-slate-800/90 rounded-2xl p-5 sm:p-6 mb-6 shadow-2xl backdrop-blur-xl overflow-hidden transition-all">
      
      {/* Decorative top ambient neon glow line */}
      <div className="absolute top-0 inset-x-0 h-[2px] bg-gradient-to-r from-transparent via-cyan-500/50 to-transparent pointer-events-none" />
      
      {/* Subtle radial ambient background glows */}
      <div className="absolute -top-20 -right-20 w-64 h-64 bg-cyan-500/5 rounded-full blur-3xl pointer-events-none" />
      <div className="absolute -bottom-20 -left-20 w-64 h-64 bg-emerald-500/5 rounded-full blur-3xl pointer-events-none" />

      {/* Top Header Row: Section Title, Architecture Badges & Live Status */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-5 pb-4 border-b border-slate-800/80">
        <div className="flex items-start sm:items-center gap-3.5">
          <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-cyan-500/20 via-emerald-500/10 to-transparent border border-cyan-500/30 flex items-center justify-center shadow-lg shadow-cyan-950/40 shrink-0">
            <Cpu className="w-5 h-5 text-cyan-400" />
          </div>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-lg font-bold tracking-tight text-white flex items-center gap-2">
                NIFTY pipeline replay
              </h2>
              <span className="text-[10px] uppercase font-mono px-2 py-0.5 rounded-full bg-cyan-500/15 text-cyan-300 border border-cyan-500/30 font-bold tracking-wider">
                Backtest Engine
              </span>
            </div>
            <p className="text-xs text-slate-400 mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-1">
              <span>Historical 1-minute candles</span>
              <span className="text-slate-600 hidden sm:inline">&bull;</span>
              <span>up to 366 calendar days</span>
              <span className="text-slate-600 hidden sm:inline">&bull;</span>
              <span className="text-slate-300 font-mono">dates in Asia/Kolkata</span>
              <span className="text-slate-600 hidden sm:inline">&bull;</span>
              <span>signals generated as candles are processed</span>
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2 self-start sm:self-center">
          {renderStatusBadge()}
        </div>
      </div>

      {/* Main Interactive Replay Control Form */}
      <form onSubmit={e => { e.preventDefault(); onPlay(); }} className="space-y-4">
        
        {/* Top Controls Grid: Model Selector, Date Range, Speed, Playback Buttons */}
        <div className="grid grid-cols-1 md:grid-cols-12 gap-3.5 items-end">
          
          {/* Model Selector (cols: 5 on md) */}
          <div className="md:col-span-5 flex flex-col gap-1.5">
            <label className="text-xs font-semibold text-slate-300 flex items-center gap-1.5">
              <Cpu className="w-3.5 h-3.5 text-cyan-400" />
              <span>Entry AI model</span>
            </label>
            <div className="flex gap-2">
              <select
                aria-label="Entry AI model"
                className="w-full bg-slate-950/90 border border-slate-700/80 hover:border-slate-600 focus:border-cyan-500 rounded-xl px-3.5 py-2 text-xs text-white disabled:opacity-50 transition-all font-mono shadow-inner focus:outline-none focus:ring-1 focus:ring-cyan-500 cursor-pointer"
                value={modelId}
                onChange={e => setModelId(e.target.value)}
                disabled={locked}
                required
              >
                {!models.length && <option value="">No available models</option>}
                {models.map(model => (
                  <option key={model.id} value={model.id}>
                    {model.display_name || model.id}
                    {model.offline_only ? ' (replay only)' : model.deployment_eligible === false ? ' (diagnostic)' : ''}
                  </option>
                ))}
              </select>
              <button
                type="button"
                className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 active:scale-95 border border-slate-700 text-xs font-semibold text-slate-200 transition-all cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed whitespace-nowrap shadow-sm"
                disabled={locked}
                onClick={refreshModels}
              >
                <RefreshCw className="w-3.5 h-3.5 text-slate-400" />
                <span>Refresh models</span>
              </button>
            </div>
          </div>

          {/* Date Range: From Date & To Date (cols: 4 on md) */}
          <div className="md:col-span-4 grid grid-cols-2 gap-2">
            <label className="flex flex-col gap-1.5 text-xs font-semibold text-slate-300 min-w-0">
              <span className="flex items-center gap-1 text-slate-300 truncate">
                <Calendar className="w-3.5 h-3.5 text-emerald-400 shrink-0" />
                <span>From date</span>
              </span>
              <input
                aria-label="From date"
                className="w-full bg-slate-950/90 border border-slate-700/80 hover:border-slate-600 focus:border-cyan-500 rounded-xl px-2.5 py-2 text-xs text-white disabled:opacity-50 transition-all font-mono shadow-inner focus:outline-none focus:ring-1 focus:ring-cyan-500"
                type="date"
                value={fromDate}
                onChange={e => setFromDate(e.target.value)}
                disabled={locked}
                required
              />
            </label>

            <label className="flex flex-col gap-1.5 text-xs font-semibold text-slate-300 min-w-0">
              <span className="flex items-center gap-1 text-slate-300 truncate">
                <Calendar className="w-3.5 h-3.5 text-emerald-400 shrink-0" />
                <span>To date</span>
              </span>
              <input
                aria-label="To date"
                className="w-full bg-slate-950/90 border border-slate-700/80 hover:border-slate-600 focus:border-cyan-500 rounded-xl px-2.5 py-2 text-xs text-white disabled:opacity-50 transition-all font-mono shadow-inner focus:outline-none focus:ring-1 focus:ring-cyan-500"
                type="date"
                value={toDate}
                min={fromDate}
                onChange={e => setToDate(e.target.value)}
                disabled={locked}
                required
              />
            </label>
          </div>

          {/* Speed Selector (cols: 3 on md) */}
          <div className="md:col-span-3 flex flex-col gap-1.5">
            <label className="text-xs font-semibold text-slate-300 flex items-center gap-1.5">
              <FastForward className="w-3.5 h-3.5 text-amber-400" />
              <span>Fast-forward speed</span>
            </label>
            <select
              aria-label="Fast-forward speed"
              className="w-full bg-slate-950/90 border border-slate-700/80 hover:border-slate-600 focus:border-cyan-500 rounded-xl px-3 py-2 text-xs text-white transition-all font-mono shadow-inner focus:outline-none focus:ring-1 focus:ring-cyan-500 cursor-pointer"
              value={speed}
              onChange={e => setSpeed(e.target.value === 'max' ? 'max' : Number(e.target.value))}
            >
              {[1, 5, 10, 50].map(value => (
                <option key={value} value={value}>{value}x</option>
              ))}
              <option value="max">Max Speed</option>
            </select>
          </div>

        </div>

        {/* Action Controls Bar: Play, Pause, Reset Buttons */}
        <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
          <div className="flex items-center gap-2">
            {/* Play / Resume Primary Button */}
            <button
              className="inline-flex items-center justify-center gap-2 px-5 py-2.5 rounded-xl bg-gradient-to-r from-emerald-500 to-teal-500 hover:from-emerald-400 hover:to-teal-400 text-slate-950 text-xs font-bold shadow-lg shadow-emerald-500/20 active:scale-95 transition-all cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed disabled:shadow-none"
              type="submit"
              disabled={!connected || !modelId || !!modelError || !validRange || !researchRangeValid || ['playing', 'preparing', 'resetting'].includes(status.state)}
            >
              <Play className="w-3.5 h-3.5 fill-current" />
              <span>{status.state === 'paused' ? 'Resume' : 'Play'}</span>
            </button>

            {/* Pause Button */}
            <button
              className="inline-flex items-center justify-center gap-1.5 px-4 py-2.5 rounded-xl bg-gradient-to-r from-amber-400 to-amber-500 hover:from-amber-300 hover:to-amber-400 text-slate-950 text-xs font-bold shadow-md shadow-amber-500/20 active:scale-95 transition-all cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed disabled:shadow-none"
              type="button"
              onClick={onPause}
              disabled={!connected || !['playing', 'preparing'].includes(status.state)}
            >
              <Pause className="w-3.5 h-3.5 fill-current" />
              <span>Pause</span>
            </button>

            {/* Reset Button */}
            <button
              className="inline-flex items-center justify-center gap-1.5 px-4 py-2.5 rounded-xl bg-slate-800 hover:bg-slate-700/90 active:scale-95 border border-slate-700 text-slate-300 hover:text-white text-xs font-semibold transition-all cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed shadow-sm"
              type="button"
              onClick={onReset}
              disabled={!connected || status.state === 'resetting'}
            >
              <RotateCcw className="w-3.5 h-3.5 text-slate-400" />
              <span>Reset</span>
            </button>
          </div>

          {/* Quick status indicator chip */}
          <div className="text-xs text-slate-400 flex items-center gap-2">
            <span className="w-2 h-2 rounded-full bg-emerald-400/80"></span>
            <span>Engine Ready</span>
          </div>
        </div>

      </form>

      {/* Alerts & Context Cards */}
      {modelError && (
        <div role="alert" className="mt-4 p-3.5 rounded-xl border border-rose-500/40 bg-rose-950/40 text-rose-300 text-xs flex items-center gap-2.5 shadow-inner">
          <AlertCircle className="w-4 h-4 text-rose-400 shrink-0" />
          <span>Could not load models: {modelError}. Check that the API is running the latest code, then refresh models.</span>
        </div>
      )}

      {selectedModel?.offline_only && (
        <div className="rounded-xl border border-amber-500/30 bg-gradient-to-r from-amber-950/40 via-amber-900/20 to-slate-950/60 p-4 mt-4 text-xs text-amber-200/95 shadow-inner">
          <p role="status" className="leading-relaxed">
            {selectedModel.architecture === 'raw_event_v2'
              ? 'Frozen model developed using 2020–2025. Replay available historical candles from 2020–2026. Performance on development dates is retrospective; 2026 is historical out-of-sample evaluation.'
              : `Raw-event fold ${selectedModel.evaluation_year}: select dates in ${selectedModel.evaluation_year} only. Offline evaluation only.`}
          </p>
          <p className="mt-1.5 text-amber-300/80 leading-relaxed">
            Historical evaluation: {selectedModel.test_signal_count ?? 'not yet evaluated'} distinct signals;
            {' '}{Number.isFinite(selectedModel.test_signals_per_session) ? selectedModel.test_signals_per_session.toFixed(2) : 'unknown'} per observed session on average.
            {' '}These are retrospective research results, not an untouched future test.
          </p>
          {!researchRangeValid && (
            <p role="alert" className="mt-2.5 font-bold text-rose-300 bg-rose-950/60 border border-rose-500/40 rounded-lg p-2.5">
              Choose a date range between {supported.from_date} and {supported.to_date} to replay this model.
            </p>
          )}
        </div>
      )}

      {selectedModel?.policy_profile === 'active_moves' && (
        <div className="p-3.5 mt-3.5 rounded-xl border border-cyan-500/30 bg-cyan-950/30 text-xs text-cyan-300 leading-relaxed shadow-sm">
          <p>
            Active movement model | Target: 2–3 signals per trading session on average, without forcing daily trades.
            {Number.isFinite(selectedModel.test_signals_per_session) && ` Evaluated test average: ${selectedModel.test_signals_per_session.toFixed(2)} per session.`}
            {' '}Confirmed price action determines direction; the models can veto weak setups. Reversals use a separate cooldown.
          </p>
        </div>
      )}

      {precisionFirst && (
        <div className="p-3.5 mt-3.5 rounded-xl border border-cyan-500/30 bg-cyan-950/30 text-xs text-cyan-300 leading-relaxed shadow-sm">
          <p>
            Precision-first model | No daily trade minimum. Acceptance target: at least 80% correct signals on validation and test.
            {Number.isFinite(selectedModel.test_signals_per_session) && ` Evaluated test average: ${selectedModel.test_signals_per_session.toFixed(2)} per session.`}
          </p>
        </div>
      )}

      {precisionFirst && selectedModel.policy && (
        <div className="px-3.5 py-2 mt-2 rounded-lg bg-slate-950/60 border border-slate-800 text-xs text-slate-400 font-mono">
          <p>
            Confidence filters: MOVE ≥ {score(selectedModel.policy.move_threshold)}
            {' | '}CALL ≥ {score(selectedModel.policy.call_threshold)}
            {' | '}PUT ≥ {score(selectedModel.policy.put_threshold)}
            {' | '}Direction gap ≥ {score(selectedModel.policy.minimum_direction_margin)}.
            {' '}Model confidence scores are not measured win probabilities.
          </p>
        </div>
      )}

      {replay?.calendar?.previous_trading_date && (
        <div className="p-3 mt-3 rounded-xl bg-slate-950/50 border border-slate-800 text-xs text-slate-400 flex items-center gap-2">
          <span className="w-1.5 h-1.5 rounded-full bg-cyan-400 shrink-0"></span>
          <p>
            Previous trading session: <span className="text-slate-200 font-semibold">{replay.calendar.previous_trading_date}</span>
            {' | '}{replay.calendar.warmup_sessions} sessions / {replay.warmup_candles?.toLocaleString()} candles loaded for feature history.
          </p>
        </div>
      )}

      {selectedModel?.deployment_eligible === false && !selectedModel?.offline_only && (
        <p role="status" className="text-xs text-amber-300 mt-3 p-3 rounded-xl bg-amber-950/30 border border-amber-800/50 leading-relaxed">
          Diagnostic model: this model has not passed all acceptance checks for {precisionFirst ? 'precision and sample support' : 'precision, sample support, and trade frequency'}. Replay signals are for evaluation.
        </p>
      )}

      {precisionFirst ? <>{strictPrecision}{resolvedPrecision}</> : <>{resolvedPrecision}{strictPrecision}</>}

      {/* Live Replay Progress & Status Output */}
      <div className="mt-5 pt-4 border-t border-slate-800/80">
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-400" aria-live="polite">
          <div className="flex items-center gap-2">
            <span className="font-mono text-white font-bold bg-slate-800/90 px-2.5 py-0.5 rounded-md border border-slate-700 uppercase tracking-wider text-[11px]">
              {status.state}
            </span>
            <span className="font-mono text-slate-300">
              {status.state} | {(status.processed || 0).toLocaleString()} / {(status.total || 0).toLocaleString()} candles
            </span>
            {totalCandles > 0 && (
              <span className="text-emerald-400 font-mono font-bold text-[11px] bg-emerald-500/10 px-1.5 py-0.5 rounded border border-emerald-500/20">
                {progressPercent}%
              </span>
            )}
          </div>
          <span className="text-[11px] text-slate-400 font-sans">
            1x = one candle per minute. Max Speed runs as fast as processing allows.
          </span>
        </div>

        {/* Modern styled progress bar */}
        <div className="mt-2.5 relative">
          <progress
            aria-label="Replay progress"
            className="w-full h-2.5 rounded-full overflow-hidden accent-emerald-500 bg-slate-800/90 shadow-inner [&::-webkit-progress-bar]:bg-slate-800/90 [&::-webkit-progress-value]:bg-gradient-to-r [&::-webkit-progress-value]:from-emerald-500 [&::-webkit-progress-value]:via-teal-400 [&::-webkit-progress-value]:to-cyan-400 [&::-moz-progress-bar]:bg-emerald-500"
            max={Math.max(status.total || 0, 1)}
            value={status.processed || 0}
          />
        </div>
      </div>

    </section>
  );
}
