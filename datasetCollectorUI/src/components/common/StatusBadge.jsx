import React from 'react';

export const StatusBadge = ({ status, label, showDot = true, size = 'md' }) => {
  const normalized = (status || '').toUpperCase();

  const isPositive = ['ONLINE', 'CONNECTED', 'ACTIVE', 'OPERATIONAL', 'COMPLETED', 'SUCCESS'].includes(normalized);
  const isWarning = ['STANDBY', 'RUNNING', 'DOWNLOADING', 'INSERTING', 'PENDING'].includes(normalized);

  let badgeStyle = 'bg-emerald-500/10 text-emerald-400 border-emerald-500/30';
  let dotStyle = 'bg-emerald-400';

  if (!isPositive) {
    if (isWarning) {
      badgeStyle = 'bg-amber-500/10 text-amber-400 border-amber-500/30';
      dotStyle = 'bg-amber-400';
    } else {
      badgeStyle = 'bg-rose-500/10 text-rose-400 border-rose-500/30';
      dotStyle = 'bg-rose-400';
    }
  }

  const sizes = {
    sm: 'text-xs px-2 py-0.5 font-mono-num',
    md: 'text-xs px-2.5 py-1 font-mono-num',
    lg: 'text-sm px-3 py-1.5 font-mono-num',
  };

  return (
    <span
      className={`inline-flex items-center gap-1.5 font-semibold rounded-md border tracking-wide uppercase ${badgeStyle} ${sizes[size]}`}
    >
      {showDot && (
        <span className={`w-1.5 h-1.5 rounded-full animate-pulse-glow ${dotStyle}`} />
      )}
      {label || status || 'UNKNOWN'}
    </span>
  );
};
