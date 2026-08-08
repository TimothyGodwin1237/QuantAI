import React from 'react';
import { DatePicker } from './DatePicker';
import { CalendarDays } from 'lucide-react';
import dayjs from 'dayjs';

export const DateRangePicker = ({ fromDate, toDate, onFromDateChange, onToDateChange }) => {
  const calculateDays = () => {
    if (!fromDate || !toDate) return 0;
    const start = dayjs(fromDate);
    const end = dayjs(toDate);
    if (!start.isValid() || !end.isValid()) return 0;
    const diff = end.diff(start, 'day') + 1;
    return diff > 0 ? diff : 0;
  };

  const daysCount = calculateDays();

  const formatDaysText = (days) => {
    if (days === 0) return '0 Days';
    if (days === 1) return '1 Day';
    if (days >= 365) {
      const years = (days / 365.25).toFixed(1);
      return `${days.toLocaleString()} Days (~${years} Years)`;
    }
    return `${days.toLocaleString()} Days`;
  };

  const setQuickRange = (days) => {
    const end = dayjs().format('YYYY-MM-DD');
    const start = dayjs().subtract(days, 'day').format('YYYY-MM-DD');
    onFromDateChange(start);
    onToDateChange(end);
  };

  return (
    <div className="flex flex-col gap-3 w-full">
      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
        <DatePicker
          label="From Date"
          value={fromDate}
          onChange={onFromDateChange}
        />
        <DatePicker
          label="To Date"
          value={toDate}
          onChange={onToDateChange}
        />
      </div>

      {/* Days Count Counter & Quick Presets Bar */}
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs pt-1">
        <div className="flex items-center gap-2">
          <span className="text-slate-500 font-medium">Quick Presets:</span>
          <button
            type="button"
            onClick={() => setQuickRange(0)}
            className="px-2 py-0.5 rounded bg-[#1f2430] hover:bg-[#2a3040] text-slate-300 font-mono-num transition-colors"
          >
            Today
          </button>
          <button
            type="button"
            onClick={() => setQuickRange(7)}
            className="px-2 py-0.5 rounded bg-[#1f2430] hover:bg-[#2a3040] text-slate-300 font-mono-num transition-colors"
          >
            7 Days
          </button>
          <button
            type="button"
            onClick={() => setQuickRange(30)}
            className="px-2 py-0.5 rounded bg-[#1f2430] hover:bg-[#2a3040] text-slate-300 font-mono-num transition-colors"
          >
            30 Days
          </button>
          <button
            type="button"
            onClick={() => setQuickRange(365)}
            className="px-2 py-0.5 rounded bg-[#1f2430] hover:bg-[#2a3040] text-slate-300 font-mono-num transition-colors"
          >
            1 Year
          </button>
          <button
            type="button"
            onClick={() => setQuickRange(365 * 6)}
            className="px-2 py-0.5 rounded bg-[#1f2430] hover:bg-[#2a3040] text-slate-300 font-mono-num transition-colors"
          >
            6 Years (2020-2026)
          </button>
        </div>

        {/* Dynamic Days Counter Badge */}
        {daysCount > 0 && (
          <div className="flex items-center gap-1.5 px-2.5 py-1 rounded-md bg-[#2962ff]/10 border border-[#2962ff]/30 text-[#2962ff] font-bold font-mono-num shadow-sm">
            <CalendarDays className="w-3.5 h-3.5" />
            <span>Range: {formatDaysText(daysCount)}</span>
          </div>
        )}
      </div>
    </div>
  );
};
