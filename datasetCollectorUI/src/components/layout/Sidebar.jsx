import React from 'react';
import { NavLink } from 'react-router-dom';
import { LayoutDashboard, History, Layers, Database, SlidersHorizontal, Settings, TableProperties, LogIn } from 'lucide-react';

export const Sidebar = () => {
  const navItems = [
    { label: 'Dashboard', path: '/', icon: LayoutDashboard },
    { label: 'Historical Data', path: '/historical', icon: History },
    { label: 'Option Collector', path: '/options', icon: Layers },
    { label: 'Database', path: '/formatter', icon: Database },
    { label: 'DB Tables', path: '/tables', icon: TableProperties },
    { label: 'Settings', path: '/settings', icon: Settings },
    { label: 'Dhan Login', path: '/login', icon: LogIn },
  ];

  return (
    <aside className="w-64 border-r border-[#2a2e39] bg-[#131722] flex flex-col justify-between p-4 shrink-0 select-none h-[calc(100vh-4rem)] sticky top-16 overflow-y-auto">
      <div className="flex flex-col gap-1">
        <div className="px-3 py-2 text-[11px] font-bold text-slate-500 uppercase tracking-widest">
          Navigation
        </div>
        {navItems.map((item) => {
          const Icon = item.icon;
          return (
            <NavLink
              key={item.path}
              to={item.path}
              className={({ isActive }) =>
                `flex items-center gap-3 px-3.5 py-2.5 rounded-lg text-sm font-semibold transition-all ${
                  isActive
                    ? 'bg-[#2962ff] text-white shadow-lg shadow-blue-900/30 font-bold'
                    : 'text-slate-400 hover:text-slate-100 hover:bg-[#1e222d]'
                }`
              }
            >
              <Icon className="w-4 h-4" />
              <span>{item.label}</span>
            </NavLink>
          );
        })}
      </div>

      {/* Terminal Info Footer */}
      <div className="p-3 rounded-lg bg-[#0b0e14] border border-[#2a2e39] text-[11px] text-slate-400 font-mono-num mt-auto">
        <div className="flex justify-between items-center mb-1">
          <span>Engine:</span>
          <span className="text-emerald-400 font-semibold">DhanHQ API v2</span>
        </div>
        <div className="flex justify-between items-center">
          <span>Target DB:</span>
          <span className="text-blue-400 font-semibold">TimescaleDB</span>
        </div>
      </div>
    </aside>
  );
};
