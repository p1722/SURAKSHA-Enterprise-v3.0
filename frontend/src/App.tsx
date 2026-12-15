import React from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { AuthProvider, useAuth } from './context/AuthContext';
import { Layout } from './components/Layout';
import { AuthPage } from './pages/AuthPage';
import { OverviewPage } from './pages/OverviewPage';
import { InventoryPage } from './pages/InventoryPage';
import { TopologyPage } from './pages/TopologyPage';
import { MonitoringPage } from './pages/MonitoringPage';
import { RiskAiPage } from './pages/RiskAiPage';
import { IncidentsPage } from './pages/IncidentsPage';
import { RecoveryPage } from './pages/RecoveryPage';
import { ChaosPage } from './pages/ChaosPage';
import { IntegrityPage } from './pages/IntegrityPage';
import { AuditReportsPage } from './pages/AuditReportsPage';
import { IamPage } from './pages/IamPage';

const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: 1, staleTime: 5000 } },
});

function AppRoutes() {
  const { session, loading } = useAuth();

  if (loading) {
    return (
      <div className="min-h-screen grid place-items-center bg-[#070e1a] text-slate-200 text-sm">
        Initializing SURAKSHA Enterprise Control Plane...
      </div>
    );
  }

  if (!session) {
    return <AuthPage />;
  }

  return (
    <Routes>
      <Route element={<Layout />}>
        <Route path="/" element={<OverviewPage />} />
        <Route path="/inventory" element={<InventoryPage />} />
        <Route path="/topology" element={<TopologyPage />} />
        <Route path="/monitoring" element={<MonitoringPage />} />
        <Route path="/risk-ai" element={<RiskAiPage />} />
        <Route path="/incidents" element={<IncidentsPage />} />
        <Route path="/recovery" element={<RecoveryPage />} />
        <Route path="/chaos" element={<ChaosPage />} />
        <Route path="/integrity" element={<IntegrityPage />} />
        <Route path="/audit" element={<AuditReportsPage />} />
        <Route path="/iam" element={<IamPage />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <BrowserRouter>
          <AppRoutes />
        </BrowserRouter>
      </AuthProvider>
    </QueryClientProvider>
  );
}
