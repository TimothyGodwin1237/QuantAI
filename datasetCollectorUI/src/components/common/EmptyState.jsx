import React from 'react';
import { Database, SearchX } from 'lucide-react';

export const EmptyState = ({
  title = 'No Data Found',
  description = 'No candle records matched your query parameters or the database is currently empty.',
  action,
}) => {
  return (
    <div className="flex flex-col items-center justify-center p-12 text-center rounded-xl border border-dashed border-[#2a2e39] bg-[#131722]/50">
      <div className="p-4 rounded-full bg-[#1e2330] text-slate-400 mb-4 border border-[#2a2e39]">
        <SearchX className="w-8 h-8" />
      </div>
      <h4 className="text-base font-bold text-slate-200">{title}</h4>
      <p className="mt-1 text-xs text-slate-400 max-w-sm leading-relaxed">{description}</p>
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
};
