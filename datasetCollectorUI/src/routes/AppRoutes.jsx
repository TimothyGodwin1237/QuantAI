import React from 'react';
import { Routes, Route, Navigate } from 'react-router-dom';
import { LoginPage } from '../pages/Login/LoginPage';
import { DashboardPage } from '../pages/Dashboard/DashboardPage';
import { HistoricalDataPage } from '../pages/HistoricalData/HistoricalDataPage';
import { OptionCollectorPage } from '../pages/OptionCollector/OptionCollectorPage';
import { TablesPage } from '../pages/Tables/TablesPage';
import { FormatterPage } from '../pages/Formatter/FormatterPage';
import { SettingsPage } from '../pages/Settings/SettingsPage';

export const AppRoutes = () => {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/" element={<DashboardPage />} />
      <Route path="/historical" element={<HistoricalDataPage />} />
      <Route path="/options" element={<OptionCollectorPage />} />
      <Route path="/database" element={<Navigate to="/formatter" replace />} />
      <Route path="/tables" element={<TablesPage />} />
      <Route path="/formatter" element={<FormatterPage />} />
      <Route path="/settings" element={<SettingsPage />} />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
};
