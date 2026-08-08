import React from 'react';
import { AlertOctagon, RotateCw } from 'lucide-react';

export const ErrorState = ({
  title = 'Failed to Load Data',
  message = 'An unexpected error occurred while communicating with the datasetCollector API.',
  onRetry,
}) => {
  return (
    <div className="flex flex-col items-center justify-center p-8 text-center rounded-xl border border-rose-500/20 bg-rose-500/5">
      <div className="p-3 rounded-full bg-rose-500/10 text-rose-400 mb-3 border border-rose-500/30">
        <AlertOctagon className="w-7 h-7" />
      </div>
      <h4 className="text-base font-bold text-slate-200">{title}</h4>
      <p className="mt-1 text-xs text-rose-300/80 max-w-md font-mono-num">{message}</p>
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="mt-4 px-4 py-2 text-xs font-semibold text-white bg-[#1e2330] hover:bg-[#282f42] rounded-lg border border-[#2a2e39] transition-all flex items-center gap-2"
        >
          <RotateCw className="w-3.5 h-3.5" />
          Retry Request
        </button>
      )}
    </div>
  );
};
