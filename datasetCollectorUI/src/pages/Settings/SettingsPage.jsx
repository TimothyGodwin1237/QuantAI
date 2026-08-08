import React, { useState, useEffect } from 'react';
import { StatusBadge } from '../../components/common/StatusBadge';
import { settingsService } from '../../services/settings.service';
import { useToast } from '../../hooks/useToast';
import { API_BASE_URL } from '../../constants/api.constants';
import { Server, Database, Key, RefreshCw, Cpu } from 'lucide-react';

export const SettingsPage = () => {
  const { toast } = useToast();
  const [loading, setLoading] = useState(false);
  const [status, setStatus] = useState({
    backendUrl: API_BASE_URL,
    backendStatus: 'ONLINE',
    databaseStatus: 'CONNECTED',
    dhanStatus: 'ACTIVE',
    smartApiStatus: 'ACTIVE',
    serverStatus: 'OPERATIONAL',
    uptime: 3600,
    timestamp: new Date().toISOString(),
  });

  const checkStatus = async () => {
    setLoading(true);
    try {
      const res = await settingsService.getSystemStatus();
      if (res) {
        setStatus(res);
        toast.success('System connection status refreshed.');
      }
    } catch (err) {
      toast.error('Failed to fetch latest system status.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    checkStatus();
  }, []);

  return (
    <div className="space-y-6">
      {/* Title Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h2 className="text-xl font-extrabold text-slate-100 tracking-tight">
            System & API Settings
          </h2>
          <p className="text-xs text-slate-400 mt-1">
            Monitor DhanHQ v2 connection endpoints, TOTP session tokens, and database engine parameters
          </p>
        </div>

        <button
          type="button"
          onClick={checkStatus}
          disabled={loading}
          className="px-4 py-2 text-xs font-semibold rounded-lg bg-[#181c27] hover:bg-[#222736] text-slate-300 border border-[#2a2e39] transition-all flex items-center gap-2"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
          <span>Ping Status</span>
        </button>
      </div>

      {/* Grid of Status Cards */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {/* Backend URL & Server Status Card */}
        <div className="p-6 rounded-xl border border-[#2a2e39] bg-[#131722] shadow-xl space-y-4">
          <div className="flex items-center justify-between pb-3 border-b border-[#2a2e39]">
            <div className="flex items-center gap-3">
              <div className="p-2.5 rounded-lg bg-blue-500/10 text-blue-400 border border-blue-500/30">
                <Server className="w-5 h-5" />
              </div>
              <div>
                <h4 className="text-sm font-bold text-slate-100">Backend API Server</h4>
                <p className="text-xs text-slate-400">datasetCollectorAPI Service</p>
              </div>
            </div>
            <StatusBadge status={status.backendStatus} />
          </div>

          <div className="space-y-3 text-xs font-mono-num">
            <div className="flex justify-between items-center py-1.5 border-b border-[#2a2e39]/40">
              <span className="text-slate-400">Backend Endpoint:</span>
              <span className="text-blue-400 font-semibold px-2 py-0.5 rounded bg-[#181c27] border border-[#2a2e39]">
                {status.backendUrl || API_BASE_URL}
              </span>
            </div>

            <div className="flex justify-between items-center py-1.5 border-b border-[#2a2e39]/40">
              <span className="text-slate-400">Server Health Status:</span>
              <StatusBadge status={status.serverStatus} size="sm" />
            </div>

            <div className="flex justify-between items-center py-1.5">
              <span className="text-slate-400">Vite Dev UI Port:</span>
              <span className="text-emerald-400 font-bold">http://localhost:3001</span>
            </div>
          </div>
        </div>

        {/* Database Status Card */}
        <div className="p-6 rounded-xl border border-[#2a2e39] bg-[#131722] shadow-xl space-y-4">
          <div className="flex items-center justify-between pb-3 border-b border-[#2a2e39]">
            <div className="flex items-center gap-3">
              <div className="p-2.5 rounded-lg bg-emerald-500/10 text-emerald-400 border border-emerald-500/30">
                <Database className="w-5 h-5" />
              </div>
              <div>
                <h4 className="text-sm font-bold text-slate-100">PostgreSQL Engine</h4>
                <p className="text-xs text-slate-400">TimescaleDB Hypertable Instance</p>
              </div>
            </div>
            <StatusBadge status={status.databaseStatus} />
          </div>

          <div className="space-y-3 text-xs font-mono-num">
            <div className="flex justify-between items-center py-1.5 border-b border-[#2a2e39]/40">
              <span className="text-slate-400">Database Name:</span>
              <span className="text-slate-200 font-semibold">trading_market_data</span>
            </div>

            <div className="flex justify-between items-center py-1.5 border-b border-[#2a2e39]/40">
              <span className="text-slate-400">Target Hypertable:</span>
              <span className="text-slate-200 font-semibold">raw_underlying_candles</span>
            </div>

            <div className="flex justify-between items-center py-1.5">
              <span className="text-slate-400">PostgreSQL Host:</span>
              <span className="text-slate-300">localhost:5432</span>
            </div>
          </div>
        </div>

        {/* DhanHQ API v2 Session Card */}
        <div className="p-6 rounded-xl border border-[#2a2e39] bg-[#131722] shadow-xl space-y-4">
          <div className="flex items-center justify-between pb-3 border-b border-[#2a2e39]">
            <div className="flex items-center gap-3">
              <div className="p-2.5 rounded-lg bg-amber-500/10 text-amber-400 border border-amber-500/30">
                <Key className="w-5 h-5" />
              </div>
              <div>
                <h4 className="text-sm font-bold text-slate-100">DhanHQ API v2</h4>
                <p className="text-xs text-slate-400">2FA TOTP Session Manager</p>
              </div>
            </div>
            <StatusBadge status={status.dhanStatus || status.smartApiStatus || 'ACTIVE'} />
          </div>

          <div className="space-y-3 text-xs font-mono-num">
            <div className="flex justify-between items-center py-1.5 border-b border-[#2a2e39]/40">
              <span className="text-slate-400">Client ID:</span>
              <span className="text-slate-200 font-semibold">1113019148</span>
            </div>

            <div className="flex justify-between items-center py-1.5 border-b border-[#2a2e39]/40">
              <span className="text-slate-400">API Key:</span>
              <span className="text-slate-200 font-semibold">a9df1c1a***</span>
            </div>

            <div className="flex justify-between items-center py-1.5">
              <span className="text-slate-400">TOTP Auth Engine:</span>
              <span className="text-emerald-400 font-semibold">otplib 2FA Memory Store</span>
            </div>
          </div>
        </div>

        {/* Client Engine Specs Card */}
        <div className="p-6 rounded-xl border border-[#2a2e39] bg-[#131722] shadow-xl space-y-4">
          <div className="flex items-center justify-between pb-3 border-b border-[#2a2e39]">
            <div className="flex items-center gap-3">
              <div className="p-2.5 rounded-lg bg-cyan-500/10 text-cyan-400 border border-cyan-500/30">
                <Cpu className="w-5 h-5" />
              </div>
              <div>
                <h4 className="text-sm font-bold text-slate-100">Frontend Environment</h4>
                <p className="text-xs text-slate-400">Vite 6 + React 19 Engine</p>
              </div>
            </div>
            <StatusBadge status="ACTIVE" />
          </div>

          <div className="space-y-3 text-xs font-mono-num">
            <div className="flex justify-between items-center py-1.5 border-b border-[#2a2e39]/40">
              <span className="text-slate-400">Strict Port Enforced:</span>
              <span className="text-emerald-400 font-bold">3001</span>
            </div>

            <div className="flex justify-between items-center py-1.5 border-b border-[#2a2e39]/40">
              <span className="text-slate-400">HTTP Client Layer:</span>
              <span className="text-blue-400 font-semibold">Axios Centralized Interceptor</span>
            </div>

            <div className="flex justify-between items-center py-1.5">
              <span className="text-slate-400">UI Component Kit:</span>
              <span className="text-purple-400 font-semibold">shadcn/ui + Tailwind CSS</span>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
