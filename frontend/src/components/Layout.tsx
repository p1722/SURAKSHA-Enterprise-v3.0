import React, { useEffect, useState } from 'react';
import { NavLink, Outlet } from 'react-router-dom';
import {
  Activity,
  AlertTriangle,
  Brain,
  DatabaseBackup,
  Flame,
  GitBranch,
  LayoutDashboard,
  LogOut,
  Moon,
  RefreshCw,
  Server,
  Shield,
  ShieldCheck,
  Sun,
  Users,
} from 'lucide-react';
import { useQueryClient } from '@tanstack/react-query';
import { useAuth } from '../context/AuthContext';
import { apiFetch } from '../api/client';

const NAV_ITEMS = [
  { to: '/', label: 'Overview', icon: LayoutDashboard },
  { to: '/inventory', label: 'Inventory & Discovery', icon: Server },
  { to: '/topology', label: 'Dependency Graph', icon: GitBranch },
  { to: '/monitoring', label: 'Live Monitoring', icon: Activity },
  { to: '/risk-ai', label: 'Risk & AI Insights', icon: Brain },
  { to: '/incidents', label: 'Incident Command', icon: AlertTriangle },
  { to: '/recovery', label: 'Recovery Center', icon: ShieldCheck },
  { to: '/chaos', label: 'Chaos Lab', icon: Flame },
  { to: '/integrity', label: 'Data Integrity', icon: DatabaseBackup },
  { to: '/audit', label: 'Audit & Reports', icon: Shield },
  { to: '/iam', label: 'Organization & IAM', icon: Users },
];

export function Layout() {
  const { session, darkMode, toggleTheme, logout } = useAuth();
  const queryClient = useQueryClient();
  const [sseConnected, setSseConnected] = useState(false);

  useEffect(() => {
    let es: EventSource | null = null;
    let cancelled = false;

    (async () => {
      try {
        const { ticket } = await apiFetch<{ ticket: string }>('/stream/ticket', { method: 'POST' });
        if (cancelled) return;
        es = new EventSource(`/api/v1/stream/events?ticket=${encodeURIComponent(ticket)}`);
        es.onopen = () => setSseConnected(true);
        es.onmessage = () => {
          setSseConnected(true);
          queryClient.invalidateQueries();
        };
        es.onerror = () => setSseConnected(false);
      } catch {
        setSseConnected(false);
      }
    })();

    return () => {
      cancelled = true;
      es?.close();
    };
  }, [queryClient]);

  return (
    <div className="min-h-screen flex flex-col lg:flex-row bg-slate-50 dark:bg-[#070e1a] text-slate-900 dark:text-slate-100">
      <aside className="w-full lg:w-64 shrink-0 border-b lg:border-b-0 lg:border-r border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0b1526] p-4 flex flex-col">
        <div className="flex items-center gap-3 px-2 py-2 mb-4">
          <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-blue-500 to-emerald-400 text-slate-950 font-black text-lg grid place-items-center">
            S
          </div>
          <div>
            <div className="font-bold tracking-wider text-sm">SURAKSHA</div>
            <div className="text-[11px] text-slate-500 dark:text-slate-400">Enterprise v3.0</div>
          </div>
        </div>

        <nav className="flex lg:flex-col gap-1 overflow-x-auto pb-2 lg:pb-0 flex-1">
          {NAV_ITEMS.map(({ to, label, icon: Icon }) => (
            <NavLink
              key={to}
              to={to}
              end={to === '/'}
              className={({ isActive }) =>
                `flex items-center gap-2.5 px-3 py-2 rounded-xl text-xs font-medium whitespace-nowrap transition ${
                  isActive
                    ? 'bg-blue-600 text-white shadow-sm'
                    : 'text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800/70'
                }`
              }
            >
              <Icon className="w-4 h-4 shrink-0" />
              <span>{label}</span>
            </NavLink>
          ))}
        </nav>

        <div className="hidden lg:block pt-4 mt-4 border-t border-slate-200 dark:border-slate-800 text-[11px] text-slate-500 dark:text-slate-400">
          <div className="font-semibold text-slate-700 dark:text-slate-200 truncate">
            {session?.organization?.name || 'Workspace'}
          </div>
          <div className="truncate">{session?.email}</div>
          <div className="mt-1 inline-block px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-[10px] uppercase">
            {session?.role}
          </div>
        </div>
      </aside>

      <div className="flex-1 flex flex-col min-w-0">
        <header className="border-b border-slate-200 dark:border-slate-800 bg-white/80 dark:bg-[#0b1526]/80 backdrop-blur px-6 py-3 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3 text-xs">
            <span
              className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full border ${
                sseConnected
                  ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-600 dark:text-emerald-300'
                  : 'border-amber-500/30 bg-amber-500/10 text-amber-600 dark:text-amber-300'
              }`}
            >
              <span className={`w-2 h-2 rounded-full ${sseConnected ? 'bg-emerald-500' : 'bg-amber-500'}`} />
              {sseConnected ? 'Live Stream Connected' : 'Polling Mode'}
            </span>
            <span className="hidden sm:inline text-amber-600 dark:text-amber-300 font-medium">
              Safe Boundary: Simulated cloud resources are explicitly labeled
            </span>
          </div>

          <div className="flex items-center gap-2">
            <button
              onClick={() => queryClient.invalidateQueries()}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 text-xs hover:bg-slate-100 dark:hover:bg-slate-800"
              title="Refresh data"
            >
              <RefreshCw className="w-3.5 h-3.5" /> Refresh
            </button>
            <button
              onClick={toggleTheme}
              className="p-2 rounded-lg border border-slate-200 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800"
              title="Toggle light/dark theme"
            >
              {darkMode ? <Sun className="w-4 h-4" /> : <Moon className="w-4 h-4" />}
            </button>
            <button
              onClick={logout}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-rose-500/30 text-rose-600 dark:text-rose-300 text-xs hover:bg-rose-500/10"
            >
              <LogOut className="w-3.5 h-3.5" /> Sign out
            </button>
          </div>
        </header>

        <main className="flex-1 p-5 lg:p-7 max-w-7xl w-full mx-auto space-y-6">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
