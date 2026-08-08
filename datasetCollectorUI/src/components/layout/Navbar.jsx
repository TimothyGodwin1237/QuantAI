import React, { useState, useEffect } from 'react';
import { StatusBadge } from '../common/StatusBadge';
import { Database, Server, Clock, Activity } from 'lucide-react';
import dayjs from 'dayjs';

export const Navbar = ({ backendStatus = 'ONLINE', databaseStatus = 'CONNECTED' }) => {
  const [currentTime, setCurrentTime] = useState(dayjs().format('DD MMM YYYY HH:mm:ss'));

  useEffect(() => {
    const timer = setInterval(() => {
      setCurrentTime(dayjs().format('DD MMM YYYY HH:mm:ss'));
    }, 1000);
    return () => clearInterval(timer);
  }, []);

  return (
    <header className="h-16 border-b border-[#2a2e39] bg-[#131722] px-6 flex items-center justify-between z-30 sticky top-0 backdrop-blur-md">
      {/* Left App Name & Brand */}
      <div className="flex items-center gap-3">
        <div className="w-9 h-9 rounded-lg bg-[#2962ff] flex items-center justify-center text-white shadow-lg shadow-blue-900/30">
          <Activity className="w-5 h-5 animate-pulse" />
        </div>
        <div>
          <h1 className="text-base font-bold text-slate-100 tracking-tight flex items-center gap-2">
            datasetCollector<span className="text-xs px-2 py-0.5 rounded bg-[#2962ff]/20 text-[#2962ff] font-mono-num">UI v1.0</span>
          </h1>
          <p className="text-[11px] text-slate-400 font-medium">DhanHQ API v2 & PostgreSQL Management Dashboard</p>
        </div>
      </div>

      {/* Right System Indicators & Live Time */}
      <div className="flex items-center gap-6">
        {/* Indicators */}
        <div className="hidden sm:flex items-center gap-4 bg-[#0b0e14] px-3.5 py-1.5 rounded-lg border border-[#2a2e39]">
          <div className="flex items-center gap-2">
            <Server className="w-3.5 h-3.5 text-slate-400" />
            <span className="text-xs font-semibold text-slate-400">Backend:</span>
            <StatusBadge status={backendStatus} size="sm" />
          </div>

          <div className="h-3 w-[1px] bg-[#2a2e39]" />

          <div className="flex items-center gap-2">
            <Database className="w-3.5 h-3.5 text-slate-400" />
            <span className="text-xs font-semibold text-slate-400">Database:</span>
            <StatusBadge status={databaseStatus} size="sm" />
          </div>
        </div>

        {/* Live Ticking Clock */}
        <div className="flex items-center gap-2 px-3 py-1.5 rounded-lg bg-[#181c27] border border-[#2a2e39] text-xs font-mono-num text-slate-200">
          <Clock className="w-3.5 h-3.5 text-[#2962ff]" />
          <span>{currentTime}</span>
        </div>
      </div>
    </header>
  );
};
