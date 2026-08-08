import React from 'react';

export const StatCard = ({
  title,
  value,
  subtitle,
  icon: Icon,
  trend,
  trendLabel,
  color = 'blue',
}) => {
  const colorStyles = {
    blue: 'border-blue-500/20 hover:border-blue-500/40 text-blue-400 bg-blue-500/5',
    green: 'border-emerald-500/20 hover:border-emerald-500/40 text-emerald-400 bg-emerald-500/5',
    amber: 'border-amber-500/20 hover:border-amber-500/40 text-amber-400 bg-amber-500/5',
    purple: 'border-purple-500/20 hover:border-purple-500/40 text-purple-400 bg-purple-500/5',
    cyan: 'border-cyan-500/20 hover:border-cyan-500/40 text-cyan-400 bg-cyan-500/5',
  };

  return (
    <div className="relative overflow-hidden rounded-xl border border-[#2a2e39] bg-[#131722] p-5 shadow-lg transition-all duration-200 hover:border-[#363c4e] group">
      <div className="flex items-start justify-between">
        <div>
          <p className="text-xs font-semibold text-slate-400 uppercase tracking-wider">
            {title}
          </p>
          <h3 className="mt-2 text-2xl font-bold text-slate-100 font-mono-num tracking-tight">
            {value}
          </h3>
          {subtitle && (
            <p className="mt-1 text-xs text-slate-400 font-mono-num">{subtitle}</p>
          )}
        </div>

        {Icon && (
          <div
            className={`p-3 rounded-lg border transition-transform duration-200 group-hover:scale-110 ${colorStyles[color]}`}
          >
            <Icon className="w-5 h-5" />
          </div>
        )}
      </div>

      {trendLabel && (
        <div className="mt-3 flex items-center gap-1.5 pt-3 border-t border-[#2a2e39]/60 text-xs">
          <span
            className={`font-semibold ${
              trend === 'up' ? 'text-emerald-400' : 'text-slate-400'
            }`}
          >
            {trendLabel}
          </span>
        </div>
      )}
    </div>
  );
};
