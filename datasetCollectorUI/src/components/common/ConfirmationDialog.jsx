import React from 'react';
import { AlertTriangle, X, Database } from 'lucide-react';
import { formatNumber } from '../../utils/formatters';

export const ConfirmationDialog = ({
  isOpen,
  onClose,
  onConfirm,
  title = 'Are you absolute sure?',
  description = 'This action cannot be undone. This will permanently delete records from PostgreSQL database.',
  recordCount = null,
  confirmText = 'Delete',
  cancelText = 'Cancel',
  isDanger = true,
  isLoading = false,
}) => {
  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/75 backdrop-blur-sm animate-in fade-in duration-200">
      <div className="relative w-full max-w-md bg-[#131722] border border-[#2a2e39] rounded-xl shadow-2xl overflow-hidden p-6 space-y-4">
        <button
          onClick={onClose}
          disabled={isLoading}
          className="absolute top-4 right-4 text-slate-400 hover:text-white p-1 rounded-md transition-colors"
        >
          <X className="w-4 h-4" />
        </button>

        <div className="flex items-start gap-4">
          <div
            className={`p-3 rounded-full shrink-0 ${
              isDanger ? 'bg-rose-500/10 text-rose-400 border border-rose-500/30' : 'bg-amber-500/10 text-amber-400 border border-amber-500/30'
            }`}
          >
            <AlertTriangle className="w-6 h-6" />
          </div>

          <div>
            <h3 className="text-lg font-bold text-slate-100">{title}</h3>
            <p className="mt-1.5 text-xs text-slate-400 leading-relaxed">{description}</p>
          </div>
        </div>

        {/* Record Count Alert Banner */}
        {recordCount !== null && recordCount !== undefined && (
          <div className="flex items-center gap-3 p-3.5 rounded-lg bg-rose-500/10 border border-rose-500/30 text-rose-300 font-mono-num text-xs">
            <Database className="w-4 h-4 text-rose-400 shrink-0" />
            <div>
              <span className="text-slate-400 block text-[11px] uppercase font-sans">Matching Database Records:</span>
              <strong className="text-rose-400 text-sm font-bold">
                {formatNumber(recordCount)} {recordCount === 1 ? 'candle record' : 'candle records'}
              </strong>{' '}
              will be permanently purged.
            </div>
          </div>
        )}

        <div className="flex items-center justify-end gap-3 pt-3 border-t border-[#2a2e39]">
          <button
            type="button"
            onClick={onClose}
            disabled={isLoading}
            className="px-4 py-2 text-xs font-semibold text-slate-300 hover:text-white bg-[#1a1f2c] hover:bg-[#252b3c] rounded-lg border border-[#2a2e39] transition-all"
          >
            {cancelText}
          </button>
          <button
            type="button"
            onClick={onConfirm}
            disabled={isLoading}
            className={`px-4 py-2 text-xs font-semibold rounded-lg shadow-lg transition-all flex items-center gap-2 ${
              isDanger
                ? 'bg-rose-600 hover:bg-rose-500 text-white shadow-rose-900/30'
                : 'bg-amber-600 hover:bg-amber-500 text-white'
            }`}
          >
            {isLoading && <span className="w-3 h-3 border-2 border-white/30 border-t-white rounded-full animate-spin" />}
            {confirmText}
          </button>
        </div>
      </div>
    </div>
  );
};
