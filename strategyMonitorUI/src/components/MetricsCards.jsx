import React from 'react';
import { TrendingUp, TrendingDown, Minus, Layers, ArrowUpRight, ArrowDownRight, Zap } from 'lucide-react';

export default function MetricsCards({ summary, candles = [] }) {
  if (!summary || candles.length === 0) return null;

  const {
    totalCandles = 0,
    callCount = 0,
    putCount = 0,
    noTradeCount = 0,
    startPrice = 0,
    endPrice = 0,
    highPrice = 0,
    lowPrice = 0,
    priceChange = 0,
    priceChangePct = 0,
  } = summary;

  const isBullish = priceChange >= 0;
  const totalSignals = callCount + putCount;

  return (
    <div className="grid grid-cols-2 lg:grid-cols-5 gap-3.5 mb-6">
      
      {/* Total Candles */}
      <div className="p-4 rounded-xl bg-slate-900/70 border border-slate-800 backdrop-blur-sm">
        <div className="flex items-center justify-between text-slate-400 text-xs font-medium mb-1">
          <span>Candles Replayed</span>
          <Layers className="w-3.5 h-3.5 text-slate-500" />
        </div>
        <div className="text-xl sm:text-2xl font-bold font-mono-nums text-white">
          {totalCandles.toLocaleString()}
        </div>
        <div className="text-[11px] text-slate-400 mt-1">
          1-min bars
        </div>
      </div>

      {/* CALL Signals */}
      <div className="p-4 rounded-xl bg-emerald-950/20 border border-emerald-500/30 backdrop-blur-sm relative overflow-hidden">
        <div className="absolute top-0 right-0 w-16 h-16 bg-emerald-500/5 rounded-full blur-xl pointer-events-none"></div>
        <div className="flex items-center justify-between text-emerald-400 text-xs font-semibold mb-1">
          <span className="flex items-center gap-1">
            <span className="w-1.5 h-1.5 rounded-full bg-emerald-400"></span>
            CALL Signals
          </span>
          <ArrowUpRight className="w-4 h-4 text-emerald-400" />
        </div>
        <div className="text-xl sm:text-2xl font-bold font-mono-nums text-emerald-400">
          {callCount}
        </div>
        <div className="text-[11px] text-emerald-300/70 mt-1 font-mono">
          {totalSignals > 0 ? `${((callCount / totalSignals) * 100).toFixed(0)}% of signals` : '0%'}
        </div>
      </div>

      {/* PUT Signals */}
      <div className="p-4 rounded-xl bg-rose-950/20 border border-rose-500/30 backdrop-blur-sm relative overflow-hidden">
        <div className="absolute top-0 right-0 w-16 h-16 bg-rose-500/5 rounded-full blur-xl pointer-events-none"></div>
        <div className="flex items-center justify-between text-rose-400 text-xs font-semibold mb-1">
          <span className="flex items-center gap-1">
            <span className="w-1.5 h-1.5 rounded-full bg-rose-400"></span>
            PUT Signals
          </span>
          <ArrowDownRight className="w-4 h-4 text-rose-400" />
        </div>
        <div className="text-xl sm:text-2xl font-bold font-mono-nums text-rose-400">
          {putCount}
        </div>
        <div className="text-[11px] text-rose-300/70 mt-1 font-mono">
          {totalSignals > 0 ? `${((putCount / totalSignals) * 100).toFixed(0)}% of signals` : '0%'}
        </div>
      </div>

      {/* Price Action Net Return */}
      <div className="p-4 rounded-xl bg-slate-900/70 border border-slate-800 backdrop-blur-sm">
        <div className="flex items-center justify-between text-slate-400 text-xs font-medium mb-1">
          <span>NIFTY Net Move</span>
          {isBullish ? (
            <TrendingUp className="w-3.5 h-3.5 text-emerald-400" />
          ) : (
            <TrendingDown className="w-3.5 h-3.5 text-rose-400" />
          )}
        </div>
        <div className={`text-xl sm:text-2xl font-bold font-mono-nums ${isBullish ? 'text-emerald-400' : 'text-rose-400'}`}>
          {isBullish ? '+' : ''}{priceChangePct.toFixed(2)}%
        </div>
        <div className="text-[11px] text-slate-400 mt-1 font-mono-nums">
          {isBullish ? '+' : ''}{priceChange.toFixed(1)} pts
        </div>
      </div>

      {/* High / Low Range */}
      <div className="col-span-2 lg:col-span-1 p-4 rounded-xl bg-slate-900/70 border border-slate-800 backdrop-blur-sm">
        <div className="flex items-center justify-between text-slate-400 text-xs font-medium mb-1">
          <span>Range (High / Low)</span>
          <Zap className="w-3.5 h-3.5 text-cyan-400" />
        </div>
        <div className="text-sm sm:text-base font-bold font-mono-nums text-white">
          {highPrice.toFixed(1)}
        </div>
        <div className="text-xs font-mono-nums text-slate-400 mt-0.5">
          Low: {lowPrice.toFixed(1)}
        </div>
      </div>

    </div>
  );
}
