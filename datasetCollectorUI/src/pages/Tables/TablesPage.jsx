import React, { useState, useEffect } from 'react';
import { databaseService } from '../../services/database.service';
import { useToast } from '../../hooks/useToast';
import { Loader } from '../../components/common/Loader';
import { formatNumber } from '../../utils/formatters';
import { Table as TableIcon, RefreshCw, Key, Zap } from 'lucide-react';

export const TablesPage = () => {
  const { toast } = useToast();
  const [dbStats, setDbStats] = useState(null);
  const [isLoading, setIsLoading] = useState(true);

  const fetchTableStats = async () => {
    setIsLoading(true);
    try {
      const res = await databaseService.getDatabaseTables();
      if (res && res.status) {
        setDbStats(res);
      }
    } catch (err) {
      toast.error('Failed to fetch database table statistics.');
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    fetchTableStats();
  }, []);

  // Filter only user-created tables (excluding system tables)
  const userTables = (dbStats?.tables || []).filter(
    (t) =>
      !t.table_name.startsWith('_timescaledb') &&
      !t.table_name.startsWith('spatial_ref') &&
      !t.table_name.includes('catalog')
  );

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 p-5 rounded-xl border border-[#2a2e39] bg-[#131722] shadow-xl">
        <div>
          <h2 className="text-xl font-extrabold text-slate-100 tracking-tight flex items-center gap-2.5">
            <TableIcon className="w-5 h-5 text-[#2962ff]" />
            PostgreSQL User Tables ({userTables.length})
          </h2>
          <p className="text-xs text-slate-400 mt-1">
            User-created database tables, row estimates, disk usage, index sizes, and hypertable properties
          </p>
        </div>

        <button
          type="button"
          onClick={fetchTableStats}
          disabled={isLoading}
          className="px-4 py-2 text-xs font-semibold rounded-lg bg-[#181c27] hover:bg-[#222736] text-slate-300 border border-[#2a2e39] transition-all flex items-center gap-2"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? 'animate-spin' : ''}`} />
          <span>Refresh Table Stats</span>
        </button>
      </div>

      {/* Main Tables Grid */}
      <div className="space-y-4">
        {isLoading ? (
          <div className="w-full bg-[#131722] border border-[#2a2e39] rounded-xl p-12 flex items-center justify-center">
            <Loader text="Analyzing PostgreSQL user tables & disk usage..." size="lg" />
          </div>
        ) : (
          <div className="w-full overflow-x-auto bg-[#131722] border border-[#2a2e39] rounded-xl shadow-xl">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-[#2a2e39] bg-[#181c27] text-[11px] font-bold uppercase tracking-wider text-slate-400 select-none">
                  <th className="py-3.5 px-4">Table Name</th>
                  <th className="py-3.5 px-4 text-right">Row Estimate</th>
                  <th className="py-3.5 px-4 text-right">Total Disk Usage</th>
                  <th className="py-3.5 px-4 text-right">Table Size</th>
                  <th className="py-3.5 px-4 text-right">Index Size</th>
                  <th className="py-3.5 px-4 text-center">Primary Key</th>
                  <th className="py-3.5 px-4 text-center">Type</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#2a2e39]/60 text-xs font-mono-num">
                {userTables && userTables.length > 0 ? (
                  userTables.map((table) => (
                    <tr key={table.table_name} className="hover:bg-[#1e222d] transition-colors group">
                      <td className="py-4 px-4 font-bold text-slate-100">
                        <div className="flex items-center gap-2.5">
                          <div className="p-2 rounded bg-[#1f2430] text-[#2962ff] border border-[#2a2e39]">
                            <TableIcon className="w-4 h-4" />
                          </div>
                          <div>
                            <span className="text-sm font-bold text-slate-100">{table.table_name}</span>
                            <span className="block text-[11px] text-slate-400 font-sans font-normal">
                              public.{table.table_name} ({table.columnsCount || 9} columns)
                            </span>
                          </div>
                        </div>
                      </td>

                      <td className="py-4 px-4 text-right font-bold text-emerald-400 text-sm">
                        {formatNumber(table.row_estimate)}
                      </td>

                      <td className="py-4 px-4 text-right font-bold text-cyan-400 text-sm">
                        {table.total_size}
                      </td>

                      <td className="py-4 px-4 text-right text-slate-300">
                        {table.table_size || 'N/A'}
                      </td>

                      <td className="py-4 px-4 text-right text-slate-400">
                        {table.index_size || 'N/A'}
                      </td>

                      <td className="py-4 px-4 text-center">
                        <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-[#181c27] text-slate-300 border border-[#2a2e39] text-[11px]">
                          <Key className="w-3 h-3 text-amber-400" />
                          <span>{table.primaryKey || 'id'}</span>
                        </span>
                      </td>

                      <td className="py-4 px-4 text-center">
                        {table.isHypertable ? (
                          <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded bg-purple-500/10 text-purple-400 border border-purple-500/30 text-xs font-bold uppercase tracking-wider">
                            <Zap className="w-3 h-3" />
                            Hypertable
                          </span>
                        ) : (
                          <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded bg-slate-800 text-slate-400 text-xs font-semibold uppercase tracking-wider">
                            Standard
                          </span>
                        )}
                      </td>
                    </tr>
                  ))
                ) : (
                  <tr>
                    <td colSpan={7} className="py-8 text-center text-slate-400 font-sans">
                      No user-created tables found in public schema.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
};
