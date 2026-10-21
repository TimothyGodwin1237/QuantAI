import React from 'react';
import { Calendar, Play, Sparkles, Filter, RefreshCw, BarChart2, Layers } from 'lucide-react';

export default function OfflineControlPanel({
  fromDate,
  setFromDate,
  toDate,
  setToDate,
  symbol,
  setSymbol,
  onSubmit,
  loading,
  presets = [],
  onSelectPreset,
  dateRangeBounds,
}) {
  return (
    <div className="bg-slate-900/80 border border-slate-800 rounded-2xl p-5 sm:p-6 shadow-xl mb-6 backdrop-blur-md">
      
      {/* Top row: Section Header & Symbol indicator */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-5 pb-4 border-b border-slate-800/80">
        <div>
          <h2 className="text-sm sm:text-base font-bold text-white flex items-center gap-2">
            <span className="p-1 rounded-md bg-emerald-500/10 text-emerald-400">
              <Calendar className="w-4 h-4" />
            </span>
            Historical Replay & Model Backtest
          </h2>
          <p className="text-xs text-slate-400 mt-0.5">
            Query NIFTY 1-minute historical candles from TimescaleDB and evaluate Entry AI signals.
          </p>
        </div>

        {/* Underlying Symbol Tag */}
        <div className="flex items-center gap-2">
          <span className="text-xs text-slate-400">Underlying:</span>
          <div className="flex items-center gap-1.5 px-3 py-1 rounded-lg bg-emerald-500/10 border border-emerald-500/30 text-emerald-300 font-mono text-xs font-bold">
            <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse"></span>
            NIFTY 50 (1m)
          </div>
        </div>
      </div>

      {/* Date Pickers & Submit Button */}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          onSubmit();
        }}
        className="grid grid-cols-1 sm:grid-cols-12 gap-4 items-end"
      >
        {/* Start Date Picker (from_date) */}
        <div className="sm:col-span-4">
          <label 
            htmlFor="from_date" 
            className="block text-xs font-semibold text-slate-300 uppercase tracking-wider mb-1.5"
          >
            Start Date (<span className="text-emerald-400 lowercase font-mono">from_date</span>)
          </label>
          <div className="relative">
            <input
              id="from_date"
              name="from_date"
              type="date"
              value={fromDate}
              onChange={(e) => setFromDate(e.target.value)}
              className="w-full px-3.5 py-2.5 rounded-xl bg-slate-950/80 border border-slate-700/80 text-white text-sm font-mono-nums focus:outline-none focus:ring-2 focus:ring-emerald-500/50 focus:border-emerald-500 transition-all cursor-pointer"
              required
            />
          </div>
        </div>

        {/* End Date Picker (to_date) */}
        <div className="sm:col-span-4">
          <label 
            htmlFor="to_date" 
            className="block text-xs font-semibold text-slate-300 uppercase tracking-wider mb-1.5"
          >
            End Date (<span className="text-emerald-400 lowercase font-mono">to_date</span>)
          </label>
          <div className="relative">
            <input
              id="to_date"
              name="to_date"
              type="date"
              value={toDate}
              onChange={(e) => setToDate(e.target.value)}
              className="w-full px-3.5 py-2.5 rounded-xl bg-slate-950/80 border border-slate-700/80 text-white text-sm font-mono-nums focus:outline-none focus:ring-2 focus:ring-emerald-500/50 focus:border-emerald-500 transition-all cursor-pointer"
              required
            />
          </div>
        </div>

        {/* Submit / Run Backtest Button */}
        <div className="sm:col-span-4">
          <button
            id="run-backtest-btn"
            type="submit"
            disabled={loading || !fromDate || !toDate}
            className={`w-full py-2.5 px-5 rounded-xl font-bold text-sm tracking-wide transition-all duration-200 flex items-center justify-center gap-2 shadow-lg cursor-pointer ${
              loading
                ? 'bg-emerald-600/50 text-slate-300 cursor-not-allowed'
                : 'bg-emerald-500 hover:bg-emerald-400 active:scale-[0.98] text-slate-950 shadow-emerald-500/25 ring-1 ring-emerald-400/50'
            }`}
          >
            {loading ? (
              <>
                <RefreshCw className="w-4 h-4 animate-spin text-slate-950" />
                <span>Processing Candles...</span>
              </>
            ) : (
              <>
                <Play className="w-4 h-4 fill-slate-950 text-slate-950" />
                <span>Submit / Run Backtest</span>
              </>
            )}
          </button>
        </div>
      </form>

      {/* Suggested Quick Presets */}
      {presets && presets.length > 0 && (
        <div className="mt-4 pt-4 border-t border-slate-800/60">
          <div className="flex items-center gap-2 text-xs text-slate-400 mb-2">
            <Sparkles className="w-3.5 h-3.5 text-amber-400" />
            <span className="font-semibold text-slate-300">Quick Testing Presets (with AI Signals):</span>
          </div>
          <div className="flex flex-wrap gap-2">
            {presets.map((preset) => {
              const isActive = fromDate === preset.from_date && toDate === preset.to_date;
              return (
                <button
                  key={preset.id}
                  type="button"
                  onClick={() => onSelectPreset(preset)}
                  className={`text-xs px-3 py-1.5 rounded-lg border transition-all flex items-center gap-1.5 cursor-pointer ${
                    isActive
                      ? 'bg-emerald-500/20 border-emerald-500/50 text-emerald-300 font-semibold shadow-sm'
                      : 'bg-slate-950/50 border-slate-800 text-slate-400 hover:text-slate-200 hover:border-slate-700 hover:bg-slate-800/40'
                  }`}
                  title={preset.description}
                >
                  <span>{preset.label}</span>
                  {preset.badge && (
                    <span className="text-[10px] px-1.5 py-0.2 rounded bg-slate-800 text-emerald-400 font-mono font-medium">
                      {preset.badge}
                    </span>
                  )}
                </button>
              );
            })}
          </div>
        </div>
      )}

    </div>
  );
}
