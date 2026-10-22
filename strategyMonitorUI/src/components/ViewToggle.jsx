import React from 'react';
import { Table, LineChart, Columns, Download } from 'lucide-react';

export default function ViewToggle({ activeView, setActiveView, onExportCsv, candleCount }) {
  return (
    <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3 mb-4">
      
      {/* View Selector [ Table View ] / [ Chart View ] */}
      <div 
        id="view-toggle-group"
        role="group"
        aria-label="View Mode Toggle"
        className="inline-flex p-1 rounded-xl bg-slate-900 border border-slate-800 shadow-inner"
      >
        {/* Table View Button */}
        <button
          id="toggle-table-view"
          type="button"
          onClick={() => setActiveView('TABLE')}
          aria-pressed={activeView === 'TABLE'}
          className={`flex items-center gap-2 px-4 py-2 rounded-lg text-xs font-bold transition-all cursor-pointer ${
            activeView === 'TABLE'
              ? 'bg-slate-800 text-white shadow-md border border-slate-700'
              : 'text-slate-400 hover:text-slate-200 hover:bg-slate-800/40'
          }`}
        >
          <Table className="w-3.5 h-3.5" />
          <span>Table View</span>
        </button>

        {/* Chart View Button */}
        <button
          id="toggle-chart-view"
          type="button"
          onClick={() => setActiveView('CHART')}
          aria-pressed={activeView === 'CHART'}
          className={`flex items-center gap-2 px-4 py-2 rounded-lg text-xs font-bold transition-all cursor-pointer ${
            activeView === 'CHART'
              ? 'bg-slate-800 text-white shadow-md border border-slate-700'
              : 'text-slate-400 hover:text-slate-200 hover:bg-slate-800/40'
          }`}
        >
          <LineChart className="w-3.5 h-3.5" />
          <span>Chart View</span>
        </button>

        {/* Split View Button */}
        <button
          id="toggle-split-view"
          type="button"
          onClick={() => setActiveView('SPLIT')}
          aria-pressed={activeView === 'SPLIT'}
          className={`hidden md:flex items-center gap-2 px-4 py-2 rounded-lg text-xs font-bold transition-all cursor-pointer ${
            activeView === 'SPLIT'
              ? 'bg-slate-800 text-white shadow-md border border-slate-700'
              : 'text-slate-400 hover:text-slate-200 hover:bg-slate-800/40'
          }`}
        >
          <Columns className="w-3.5 h-3.5" />
          <span>Split View</span>
        </button>
      </div>

      {/* CSV Export Button */}
      {candleCount > 0 && onExportCsv && (
        <button
          type="button"
          onClick={onExportCsv}
          className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-800 hover:border-slate-700 text-slate-300 hover:text-white text-xs font-medium transition-all cursor-pointer"
        >
          <Download className="w-3.5 h-3.5 text-slate-400" />
          <span>Export CSV ({candleCount})</span>
        </button>
      )}

    </div>
  );
}
