import React from 'react';
import { WifiOff, AlertTriangle, ArrowRight, Server, ShieldAlert, Cpu, RefreshCw } from 'lucide-react';

export default function OnlineView({ onSwitchToOffline }) {
  return (
    <div className="max-w-4xl mx-auto py-12 px-4 animate-fade-in">
      <div className="relative rounded-2xl p-8 sm:p-10 border border-slate-800 bg-gradient-to-b from-slate-900/90 to-[#0d121f] shadow-2xl overflow-hidden">
        
        {/* Ambient background glow */}
        <div className="absolute top-0 right-1/4 w-96 h-96 bg-rose-500/5 rounded-full blur-3xl pointer-events-none"></div>
        <div className="absolute bottom-0 left-1/4 w-96 h-96 bg-cyan-500/5 rounded-full blur-3xl pointer-events-none"></div>

        <div className="relative z-10 text-center max-w-2xl mx-auto">
          {/* Beacon Icon */}
          <div className="w-16 h-16 mx-auto mb-6 rounded-2xl bg-slate-800/80 border border-slate-700/80 flex items-center justify-center text-amber-400 shadow-xl shadow-amber-950/20">
            <WifiOff className="w-8 h-8 text-amber-400" />
          </div>

          <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-amber-500/10 border border-amber-500/20 text-amber-400 text-xs font-semibold mb-4">
            <AlertTriangle className="w-3.5 h-3.5" />
            <span>Live WebSocket Feeder Status</span>
          </div>

          <h2 className="text-2xl sm:text-3xl font-extrabold text-white tracking-tight mb-3">
            Live websocket connection offline - coming soon
          </h2>
          
          <p className="text-slate-400 text-sm sm:text-base leading-relaxed mb-8">
            Live broker execution and real-time NIFTY tick streaming are currently in standby mode. 
            Live broker ordering (Dhan / AngelOne) is safety-locked to prevent unintended live market orders during quantitative engine validation.
          </p>

          {/* Architecture Status Grid */}
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3.5 text-left mb-8">
            <div className="p-4 rounded-xl bg-slate-950/60 border border-slate-800/80">
              <div className="flex items-center justify-between mb-2">
                <span className="text-xs text-slate-400 font-medium">Market Data Feed</span>
                <span className="inline-block w-2 h-2 rounded-full bg-amber-400 animate-pulse"></span>
              </div>
              <div className="text-sm font-bold text-slate-200">DhanHQ Intraday WS</div>
              <div className="text-[11px] text-amber-400/90 mt-1 font-mono">STANDBY / OFFLINE</div>
            </div>

            <div className="p-4 rounded-xl bg-slate-950/60 border border-slate-800/80">
              <div className="flex items-center justify-between mb-2">
                <span className="text-xs text-slate-400 font-medium">AI Signal Engine</span>
                <span className="inline-block w-2 h-2 rounded-full bg-emerald-400"></span>
              </div>
              <div className="text-sm font-bold text-slate-200">Entry AI (XGBoost)</div>
              <div className="text-[11px] text-emerald-400 mt-1 font-mono">READY (Loaded)</div>
            </div>

            <div className="p-4 rounded-xl bg-slate-950/60 border border-slate-800/80">
              <div className="flex items-center justify-between mb-2">
                <span className="text-xs text-slate-400 font-medium">Execution Router</span>
                <span className="inline-block w-2 h-2 rounded-full bg-rose-500"></span>
              </div>
              <div className="text-sm font-bold text-slate-200">Broker Execution</div>
              <div className="text-[11px] text-rose-400 mt-1 font-mono">DISCONNECTED (Safety)</div>
            </div>
          </div>

          {/* Action to switch to Offline Backtest */}
          <div className="flex flex-col sm:flex-row items-center justify-center gap-3">
            <button
              id="switch-to-offline-btn"
              type="button"
              onClick={onSwitchToOffline}
              className="w-full sm:w-auto px-6 py-3 rounded-xl bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-bold text-sm tracking-wide transition-all shadow-lg shadow-emerald-500/25 flex items-center justify-center gap-2 cursor-pointer"
            >
              <span>Switch to Offline Backtest Mode</span>
              <ArrowRight className="w-4 h-4" />
            </button>
          </div>

        </div>

      </div>
    </div>
  );
}
