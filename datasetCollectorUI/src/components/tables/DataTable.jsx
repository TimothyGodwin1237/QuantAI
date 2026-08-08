import React from 'react';
import { ArrowUpDown, ArrowUp, ArrowDown } from 'lucide-react';
import { formatNumber, formatDateTime, formatTimeframeName } from '../../utils/formatters';
import { Loader } from '../common/Loader';
import { EmptyState } from '../common/EmptyState';

export const DataTable = ({
  data = [],
  isLoading = false,
  sortColumn,
  sortDirection,
  onSort,
}) => {
  const handleHeaderClick = (colKey) => {
    if (onSort) {
      if (sortColumn === colKey) {
        onSort(colKey, sortDirection === 'asc' ? 'desc' : 'asc');
      } else {
        onSort(colKey, 'asc');
      }
    }
  };

  const renderSortIcon = (colKey) => {
    if (sortColumn !== colKey) return <ArrowUpDown className="w-3 h-3 opacity-40 group-hover:opacity-100" />;
    return sortDirection === 'asc' ? (
      <ArrowUp className="w-3 h-3 text-[#2962ff]" />
    ) : (
      <ArrowDown className="w-3 h-3 text-[#2962ff]" />
    );
  };

  if (isLoading) {
    return (
      <div className="w-full bg-[#131722] border border-[#2a2e39] rounded-t-xl min-h-[300px] flex items-center justify-center">
        <Loader text="Querying database candles..." size="lg" />
      </div>
    );
  }

  if (!data || data.length === 0) {
    return (
      <div className="w-full bg-[#131722] border border-[#2a2e39] rounded-t-xl p-8">
        <EmptyState />
      </div>
    );
  }

  return (
    <div className="w-full overflow-x-auto bg-[#131722] border border-[#2a2e39] rounded-t-xl shadow-xl">
      <table className="w-full text-left border-collapse">
        <thead>
          <tr className="border-b border-[#2a2e39] bg-[#181c27] text-[11px] font-bold uppercase tracking-wider text-slate-400 select-none">
            <th
              onClick={() => handleHeaderClick('symbol')}
              className="py-3 px-4 cursor-pointer hover:text-slate-100 transition-colors"
            >
              <div className="flex items-center gap-1.5 group">
                <span>Symbol</span>
                {renderSortIcon('symbol')}
              </div>
            </th>

            <th
              onClick={() => handleHeaderClick('token')}
              className="py-3 px-4 cursor-pointer hover:text-slate-100 transition-colors"
            >
              <div className="flex items-center gap-1.5 group">
                <span>Token ID</span>
                {renderSortIcon('token')}
              </div>
            </th>

            <th
              onClick={() => handleHeaderClick('interval')}
              className="py-3 px-4 cursor-pointer hover:text-slate-100 transition-colors"
            >
              <div className="flex items-center gap-1.5 group">
                <span>Interval</span>
                {renderSortIcon('interval')}
              </div>
            </th>

            <th
              onClick={() => handleHeaderClick('timestamp')}
              className="py-3 px-4 cursor-pointer hover:text-slate-100 transition-colors"
            >
              <div className="flex items-center gap-1.5 group">
                <span>Timestamp</span>
                {renderSortIcon('timestamp')}
              </div>
            </th>

            <th
              onClick={() => handleHeaderClick('open')}
              className="py-3 px-4 text-right cursor-pointer hover:text-slate-100 transition-colors"
            >
              <div className="flex items-center justify-end gap-1.5 group">
                <span>Open</span>
                {renderSortIcon('open')}
              </div>
            </th>

            <th
              onClick={() => handleHeaderClick('high')}
              className="py-3 px-4 text-right cursor-pointer hover:text-slate-100 transition-colors"
            >
              <div className="flex items-center justify-end gap-1.5 group">
                <span>High</span>
                {renderSortIcon('high')}
              </div>
            </th>

            <th
              onClick={() => handleHeaderClick('low')}
              className="py-3 px-4 text-right cursor-pointer hover:text-slate-100 transition-colors"
            >
              <div className="flex items-center justify-end gap-1.5 group">
                <span>Low</span>
                {renderSortIcon('low')}
              </div>
            </th>

            <th
              onClick={() => handleHeaderClick('close')}
              className="py-3 px-4 text-right cursor-pointer hover:text-slate-100 transition-colors"
            >
              <div className="flex items-center justify-end gap-1.5 group">
                <span>Close</span>
                {renderSortIcon('close')}
              </div>
            </th>

            <th
              onClick={() => handleHeaderClick('volume')}
              className="py-3 px-4 text-right cursor-pointer hover:text-slate-100 transition-colors"
            >
              <div className="flex items-center justify-end gap-1.5 group">
                <span>Volume</span>
                {renderSortIcon('volume')}
              </div>
            </th>
          </tr>
        </thead>

        <tbody className="divide-y divide-[#2a2e39]/60 text-xs font-mono-num">
          {data.map((row, index) => {
            const isBullish = row.close >= row.open;
            const priceColorClass = isBullish ? 'text-emerald-400' : 'text-rose-400';

            return (
              <tr
                key={row.id || `${row.symbol}-${row.timestamp}-${index}`}
                className="hover:bg-[#1e222d] transition-colors group"
              >
                <td className="py-3 px-4 font-bold text-slate-100">
                  <div className="flex items-center gap-2">
                    <span className={`w-1.5 h-1.5 rounded-full ${isBullish ? 'bg-emerald-400' : 'bg-rose-400'}`} />
                    <span>{row.symbol}</span>
                  </div>
                </td>

                <td className="py-3 px-4 text-slate-300 font-mono-num font-semibold">
                  <span className="px-2 py-0.5 rounded bg-[#1f2430] text-amber-300 text-[11px]">
                    {row.token || row.symboltoken || 'N/A'}
                  </span>
                </td>

                <td className="py-3 px-4 text-slate-400 font-sans font-semibold">
                  <span className="px-2 py-0.5 rounded bg-[#1f2430] text-slate-300 text-[11px]">
                    {formatTimeframeName(row.interval)}
                  </span>
                </td>

                <td className="py-3 px-4 text-slate-300">
                  {formatDateTime(row.timestamp)}
                </td>

                <td className="py-3 px-4 text-right text-slate-200">
                  {Number(row.open).toFixed(2)}
                </td>

                <td className="py-3 px-4 text-right text-emerald-400">
                  {Number(row.high).toFixed(2)}
                </td>

                <td className="py-3 px-4 text-right text-rose-400">
                  {Number(row.low).toFixed(2)}
                </td>

                <td className={`py-3 px-4 text-right font-bold ${priceColorClass}`}>
                  {Number(row.close).toFixed(2)}
                </td>

                <td className="py-3 px-4 text-right text-slate-400">
                  {formatNumber(row.volume)}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
};
