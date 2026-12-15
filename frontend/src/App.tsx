import React, { Suspense, lazy } from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { AuthProvider, useAuth } from './context/AuthContext';
import { Layout } from './components/Layout';
import { AuthPage } from './pages/AuthPage';

const OverviewPage = lazy(() => import('./pages/OverviewPage').then((m) => ({ default: m.OverviewPage })));
const InventoryPage = lazy(() => import('./pages/InventoryPage').then((m) => ({ default: m.InventoryPage })));
const TopologyPage = lazy(() => import('./pages/TopologyPage').then((m) => ({ default: m.TopologyPage })));
const MonitoringPage = lazy(() => import('./pages/MonitoringPage').then((m) => ({ default: m.MonitoringPage })));
const RiskAiPage = lazy(() => import('./pages/RiskAiPage').then((m) => ({ default: m.RiskAiPage })));
const IncidentsPage = lazy(() => import('./pages/IncidentsPage').then((m) => ({ default: m.IncidentsPage })));
const RecoveryPage = lazy(() => import('./pages/RecoveryPage').then((m) => ({ default: m.RecoveryPage })));
const ChaosPage = lazy(() => import('./pages/ChaosPage').then((m) => ({ default: m.ChaosPage })));
const IntegrityPage = lazy(() => import('./pages/IntegrityPage').then((m) => ({ default: m.IntegrityPage })));
const AuditReportsPage = lazy(() => import('./pages/AuditReportsPage').then((m) => ({ default: m.AuditReportsPage })));
const IamPage = lazy(() => import('./pages/IamPage').then((m) => ({ default: m.IamPage })));

const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: 1, staleTime: 5000 } },
});

function PageLoader() {
  return <div className="p-6 text-xs text-slate-500">Loading module...</div>;
}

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
    <Suspense fallback={<PageLoader />}>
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
    </Suspense>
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
