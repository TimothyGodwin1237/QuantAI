import React from 'react';
import { Clock } from 'lucide-react';
import { TIMEFRAMES } from '../../constants/timeframes.constants';

export const TimeframeSelect = ({ value, onChange, label = 'Timeframe' }) => {
  return (
    <div className="flex flex-col gap-1.5 w-full">
      {label && (
        <label className="text-xs font-semibold text-slate-400 uppercase tracking-wider">
          {label}
        </label>
      )}
      <div className="relative flex items-center">
        <Clock className="absolute left-3 w-4 h-4 text-slate-400 pointer-events-none" />
        <select
          value={value}
          onChange={(e) => onChange(e.target.value)}
          className="w-full pl-10 pr-8 py-2.5 bg-[#181c27] text-slate-100 rounded-lg border border-[#2a2e39] focus:outline-none focus:border-[#2962ff] focus:ring-1 focus:ring-[#2962ff] text-sm font-medium transition-all appearance-none cursor-pointer"
        >
          {TIMEFRAMES.map((tf) => (
            <option key={tf.value} value={tf.value} className="bg-[#131722] text-slate-200">
              {tf.label} ({tf.shortLabel})
            </option>
          ))}
        </select>
        <div className="absolute right-3 pointer-events-none text-slate-400 text-xs">▼</div>
      </div>
    </div>
  );
};
