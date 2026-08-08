import React, { useEffect, useRef } from 'react';
import { StatusBadge } from '../common/StatusBadge';
import { Terminal, RefreshCw, AlertCircle, CheckCircle2, Database, Download, Calendar } from 'lucide-react';
import { formatNumber } from '../../utils/formatters';

export const CollectionProgress = ({
  progress = 0,
  symbol = 'N/A',
  downloadedCandles = 0,
  insertedCandles = 0,
  currentDate = 'N/A',
  status = 'IDLE',
  errorMessage = null,
  activeChunk = null, // { current: 1, total: 12, label: 'Jan 2024' }
  logs = [],
}) => {
  const terminalEndRef = useRef(null);

  const isRunning = status === 'RUNNING' || status === 'DOWNLOADING' || status === 'INSERTING';
  const isSuccess = status === 'COMPLETED';
  const isFailed = status === 'FAILED';

  useEffect(() => {
    if (terminalEndRef.current) {
      terminalEndRef.current.scrollIntoView({ behavior: 'smooth' });
    }
  }, [logs, progress]);

  return (
    <div className="rounded-xl border border-[#2a2e39] bg-[#131722] p-5 shadow-2xl space-y-4 font-mono-num">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-3">
          <div className="p-2.5 rounded-lg bg-[#2962ff]/10 text-[#2962ff] border border-[#2962ff]/30">
            <Terminal className="w-5 h-5" />
          </div>
          <div>
            <h4 className="text-sm font-bold text-slate-100 flex items-center gap-2">
              Collection Pipeline Console
              {activeChunk && (
                <span className="text-[11px] px-2 py-0.5 rounded bg-[#2962ff]/20 text-[#2962ff] font-bold">
                  Chunk {activeChunk.current}/{activeChunk.total} ({activeChunk.label})
                </span>
              )}
            </h4>
            <p className="text-xs text-slate-400 font-sans">
              SmartAPI Month-by-Month Chunk Collector & PostgreSQL Hypertable Engine
            </p>
          </div>
        </div>

        <StatusBadge status={status} />
      </div>

      {/* Progress Bar Container */}
      <div className="space-y-1.5">
        <div className="flex justify-between text-xs font-semibold">
          <span className="text-slate-400 font-sans">Overall Pipeline Progress</span>
          <span className="text-slate-200">{Math.round(progress)}%</span>
        </div>
        <div className="w-full h-3 rounded-full bg-[#0b0e14] overflow-hidden border border-[#2a2e39] p-0.5">
          <div
            className={`h-full transition-all duration-300 rounded-full ${
              isFailed
                ? 'bg-rose-500'
                : isSuccess
                ? 'bg-emerald-500'
                : 'bg-gradient-to-r from-blue-600 via-cyan-400 to-emerald-400 animate-pulse'
            }`}
            style={{ width: `${Math.min(100, Math.max(0, progress))}%` }}
          />
        </div>
      </div>

      {/* Metrics Row */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 pt-1">
        <div className="p-3 rounded-lg bg-[#0b0e14] border border-[#2a2e39]/60">
          <span className="text-[11px] font-semibold text-slate-400 uppercase font-sans">Symbol</span>
          <p className="text-sm font-bold text-slate-100 mt-0.5">{symbol}</p>
        </div>

        <div className="p-3 rounded-lg bg-[#0b0e14] border border-[#2a2e39]/60">
          <span className="text-[11px] font-semibold text-slate-400 uppercase font-sans">Downloaded</span>
          <p className="text-sm font-bold text-blue-400 mt-0.5">
            {formatNumber(downloadedCandles)}
          </p>
        </div>

        <div className="p-3 rounded-lg bg-[#0b0e14] border border-[#2a2e39]/60">
          <span className="text-[11px] font-semibold text-slate-400 uppercase font-sans">Inserted</span>
          <p className="text-sm font-bold text-emerald-400 mt-0.5">
            {formatNumber(insertedCandles)}
          </p>
        </div>

        <div className="p-3 rounded-lg bg-[#0b0e14] border border-[#2a2e39]/60">
          <span className="text-[11px] font-semibold text-slate-400 uppercase font-sans">Active Range</span>
          <p className="text-xs font-bold text-slate-300 mt-1 truncate">
            {currentDate}
          </p>
        </div>
      </div>

      {/* Interactive Hacker/Trading Terminal Log Console */}
      <div className="rounded-lg bg-[#070a10] border border-[#2a2e39] overflow-hidden shadow-inner">
        {/* Terminal Top Window Bar */}
        <div className="bg-[#121622] px-4 py-2 flex items-center justify-between border-b border-[#2a2e39] select-none">
          <div className="flex items-center gap-2">
            <span className="w-3 h-3 rounded-full bg-rose-500/80 inline-block" />
            <span className="w-3 h-3 rounded-full bg-amber-500/80 inline-block" />
            <span className="w-3 h-3 rounded-full bg-emerald-500/80 inline-block" />
            <span className="text-xs font-bold text-slate-400 ml-2 font-mono-num">
              smartapi-pipeline@collector:~
            </span>
          </div>
          <span className="text-[11px] text-slate-500 font-mono-num">bash --live</span>
        </div>

        {/* Live Terminal Output Stream */}
        <div className="p-4 max-h-52 overflow-y-auto space-y-1.5 text-xs font-mono-num text-slate-300 leading-relaxed scrollbar-thin">
          {logs && logs.length > 0 ? (
            logs.map((log, idx) => (
              <div key={idx} className="flex items-start gap-2">
                <span className="text-slate-500 shrink-0">[{log.time || 'LIVE'}]</span>
                <span
                  className={
                    log.type === 'ERROR'
                      ? 'text-rose-400 font-bold'
                      : log.type === 'SUCCESS'
                      ? 'text-emerald-400 font-bold'
                      : log.type === 'CHUNK'
                      ? 'text-cyan-400'
                      : 'text-slate-300'
                  }
                >
                  {log.message}
                </span>
              </div>
            ))
          ) : (
            <div className="text-slate-500 italic">
              {isRunning
                ? 'Initializing SmartAPI connection & monthly interval chunker...'
                : 'Pipeline idle. Select symbol and date range above and click "Fetch Historical Data" to begin collection.'}
            </div>
          )}
          <div ref={terminalEndRef} />
        </div>
      </div>

      {errorMessage && (
        <div className="flex items-center gap-2 p-3 rounded-lg bg-rose-500/10 border border-rose-500/30 text-rose-400 text-xs font-mono-num">
          <AlertCircle className="w-4 h-4 shrink-0" />
          <span>{errorMessage}</span>
        </div>
      )}
    </div>
  );
};
