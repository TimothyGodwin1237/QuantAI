import React from 'react';
import { Loader2 } from 'lucide-react';

export const Loader = ({ text = 'Fetching dataset...', size = 'md', className = '' }) => {
  const sizes = {
    sm: 'w-4 h-4',
    md: 'w-7 h-7',
    lg: 'w-10 h-10',
  };

  return (
    <div className={`flex flex-col items-center justify-center gap-3 p-6 text-slate-400 ${className}`}>
      <Loader2 className={`animate-spin text-[#2962ff] ${sizes[size]}`} />
      {text && <p className="text-xs font-semibold uppercase tracking-wider text-slate-400">{text}</p>}
    </div>
  );
};
