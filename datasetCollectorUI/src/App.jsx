import React from 'react';
import { BrowserRouter } from 'react-router-dom';
import { ToastProvider } from './hooks/useToast';
import { MainLayout } from './components/layout/MainLayout';
import { AppRoutes } from './routes/AppRoutes';

export default function App() {
  return (
    <BrowserRouter>
      <ToastProvider>
        <MainLayout>
          <AppRoutes />
        </MainLayout>
      </ToastProvider>
    </BrowserRouter>
  );
}
