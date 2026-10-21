import React from 'react';
import { Activity, Radio, Database, ShieldCheck, Cpu } from 'lucide-react';

export default function Header({ mode, setMode, apiOnline, dbCandleCount }) {
  return (
    <header className="border-b border-slate-800/80 bg-[#0B0F19]/90 backdrop-blur-md sticky top-0 z-50 px-4 lg:px-8 py-3.5 transition-all">
      <div className="max-w-7xl mx-auto flex flex-col sm:flex-row items-center justify-between gap-4">
        
        {/* Brand & System Status */}
        <div className="flex items-center gap-3.5">
          <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-emerald-500/20 via-cyan-500/10 to-transparent border border-emerald-500/30 flex items-center justify-center shadow-lg shadow-emerald-950/40">
            <Activity className="w-5 h-5 text-emerald-400" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h1 className="text-lg font-bold tracking-tight text-white flex items-center gap-1.5">
                Quant<span className="text-emerald-400 font-extrabold">AI</span>
                <span className="text-xs uppercase tracking-widest px-1.5 py-0.5 rounded bg-emerald-500/10 text-emerald-300 font-mono border border-emerald-500/20 font-semibold">
                  NIFTY 1M
                </span>
              </h1>
            </div>
            <p className="text-xs text-slate-400 font-medium flex items-center gap-2">
              Quantitative Trading Engine Monitor
              <span className="inline-block w-1 h-1 rounded-full bg-slate-600"></span>
              <span className="flex items-center gap-1 text-[11px] text-slate-400">
                <span className={`w-1.5 h-1.5 rounded-full ${apiOnline ? 'bg-emerald-400 animate-pulse' : 'bg-rose-500'}`}></span>
                {apiOnline ? 'Strategy Monitor API Online (3002)' : 'API Offline'}
              </span>
            </p>
          </div>
        </div>

        {/* Center / Right: Mode Switcher [ ONLINE vs OFFLINE ] */}
        <div className="flex items-center gap-3">
          <div className="text-xs text-slate-400 font-medium hidden md:block">
            Engine Mode:
          </div>
          
          <div 
            id="engine-mode-toggle"
            role="group"
            aria-label="Engine Mode Selector"
            className="flex items-center p-1 rounded-xl bg-slate-900/90 border border-slate-800 shadow-inner"
          >
            {/* ONLINE Mode Button */}
            <button
              id="mode-btn-online"
              type="button"
              onClick={() => setMode('ONLINE')}
              className={`flex items-center gap-2 px-4 py-2 rounded-lg text-xs font-semibold tracking-wide transition-all duration-200 cursor-pointer ${
                mode === 'ONLINE'
                  ? 'bg-rose-500/20 text-rose-300 border border-rose-500/30 shadow-md shadow-rose-950/50'
                  : 'text-slate-400 hover:text-slate-200 hover:bg-slate-800/40'
              }`}
            >
              <Radio className={`w-3.5 h-3.5 ${mode === 'ONLINE' ? 'text-rose-400 animate-pulse' : 'text-slate-400'}`} />
              <span>ONLINE</span>
              {mode === 'ONLINE' && (
                <span className="w-1.5 h-1.5 rounded-full bg-rose-400 animate-ping"></span>
              )}
            </button>

            {/* OFFLINE Mode Button */}
            <button
              id="mode-btn-offline"
              type="button"
              onClick={() => setMode('OFFLINE')}
              className={`flex items-center gap-2 px-4 py-2 rounded-lg text-xs font-semibold tracking-wide transition-all duration-200 cursor-pointer ${
                mode === 'OFFLINE'
                  ? 'bg-emerald-500 text-slate-950 font-bold shadow-lg shadow-emerald-500/25 ring-1 ring-emerald-400/50'
                  : 'text-slate-400 hover:text-slate-200 hover:bg-slate-800/40'
              }`}
            >
              <Database className={`w-3.5 h-3.5 ${mode === 'OFFLINE' ? 'text-slate-950' : 'text-slate-400'}`} />
              <span>OFFLINE (Backtest)</span>
            </button>
          </div>

          {/* Database Candle Badge */}
          {dbCandleCount > 0 && (
            <div className="hidden lg:flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-slate-900/80 border border-slate-800/80 text-[11px] text-slate-400 font-mono-nums">
              <Cpu className="w-3 h-3 text-cyan-400" />
              <span>{(dbCandleCount / 1000).toFixed(0)}k candles</span>
            </div>
          )}
        </div>

      </div>
    </header>
  );
}
