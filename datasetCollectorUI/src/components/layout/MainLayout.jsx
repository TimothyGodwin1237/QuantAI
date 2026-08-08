import React, { useState, useEffect } from 'react';
import { Navbar } from './Navbar';
import { Sidebar } from './Sidebar';
import { ToastContainer } from '../common/Toast';
import { settingsService } from '../../services/settings.service';

export const MainLayout = ({ children }) => {
  const [systemStatus, setSystemStatus] = useState({
    backendStatus: 'ONLINE',
    databaseStatus: 'CONNECTED',
  });

  useEffect(() => {
    const fetchStatus = async () => {
      try {
        const res = await settingsService.getSystemStatus();
        if (res) {
          setSystemStatus({
            backendStatus: res.backendStatus || 'ONLINE',
            databaseStatus: res.databaseStatus || 'CONNECTED',
          });
        }
      } catch (err) {
        setSystemStatus({
          backendStatus: 'OFFLINE',
          databaseStatus: 'DISCONNECTED',
        });
      }
    };

    fetchStatus();
    const interval = setInterval(fetchStatus, 15000);
    return () => clearInterval(interval);
  }, []);

  return (
    <div className="min-h-screen flex flex-col bg-[#0b0e14] text-slate-100 antialiased font-sans">
      <Navbar
        backendStatus={systemStatus.backendStatus}
        databaseStatus={systemStatus.databaseStatus}
      />
      <div className="flex flex-1 overflow-hidden">
        <Sidebar />
        <main className="flex-1 overflow-y-auto p-6 bg-[#0b0e14] h-[calc(100vh-4rem)]">
          <div className="max-w-7xl mx-auto space-y-6">{children}</div>
        </main>
      </div>
      <ToastContainer />
    </div>
  );
};
