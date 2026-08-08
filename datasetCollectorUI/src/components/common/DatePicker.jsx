import React from 'react';
import { Calendar } from 'lucide-react';

export const DatePicker = ({ label, value, onChange, min, max, required = false }) => {
  return (
    <div className="flex flex-col gap-1.5 w-full">
      {label && (
        <label className="text-xs font-semibold text-slate-400 uppercase tracking-wider flex items-center justify-between">
          <span>{label}</span>
          {required && <span className="text-rose-400 text-xs">*</span>}
        </label>
      )}
      <div className="relative flex items-center">
        <Calendar className="absolute left-3 w-4 h-4 text-slate-400 pointer-events-none" />
        <input
          type="date"
          value={value}
          onChange={(e) => onChange(e.target.value)}
          min={min}
          max={max}
          className="w-full pl-10 pr-3 py-2.5 bg-[#181c27] text-slate-100 placeholder-slate-500 rounded-lg border border-[#2a2e39] focus:outline-none focus:border-[#2962ff] focus:ring-1 focus:ring-[#2962ff] text-sm font-mono-num transition-all"
        />
      </div>
    </div>
  );
};
