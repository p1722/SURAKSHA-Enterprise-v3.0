import React from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Bar, BarChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { apiFetch } from '../api/client';
import { Panel, ProvenanceBadge, StatusBadge } from '../components/Badges';
import { useAuth } from '../context/AuthContext';

export function OverviewPage() {
  const { hasPermission } = useAuth();
  const queryClient = useQueryClient();

  const overviewQ = useQuery({
    queryKey: ['overview'],
    queryFn: () => apiFetch<Record<string, number>>('/overview'),
    refetchInterval: 15000,
  });
  const servicesQ = useQuery({
    queryKey: ['services'],
    queryFn: () => apiFetch<Array<Record<string, unknown>>>('/services'),
  });
  const readinessQ = useQuery({
    queryKey: ['readiness'],
    queryFn: () => apiFetch<{ score: number; rating: string; issues: string[]; disclaimer: string }>('/readiness'),
  });
  const incidentsQ = useQuery({
    queryKey: ['incidents'],
    queryFn: () => apiFetch<Array<Record<string, unknown>>>('/incidents?limit=6'),
  });

  const resetMut = useMutation({
    mutationFn: () => apiFetch('/reset', { method: 'POST' }),
    onSuccess: () => queryClient.invalidateQueries(),
  });

  const o = overviewQ.data;
  const r = readinessQ.data;
  const chartData = (servicesQ.data || [])
    .filter((s) => s.status !== 'standby')
    .map((s) => ({ name: String(s.slug), latency: Number(s.latency_ms ?? 0), availability: Number(s.availability_pct ?? 0) }));

  return (
    <div className="space-y-6">
      <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-gradient-to-r from-slate-900 via-[#102542] to-[#0d3330] text-white p-6 flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold">Infrastructure Resilience Command Center</h1>
          <p className="text-sm text-slate-300 mt-1">
            Monitor health, analyze dependency blast radius, assess risk, and orchestrate approval-gated recovery.
          </p>
        </div>
        {hasPermission('services:write') && (
          <button
            onClick={() => {
              if (confirm('Reset this organization workspace to baseline simulated demo state?')) resetMut.mutate();
            }}
            className="px-4 py-2 rounded-xl bg-white/10 hover:bg-white/20 border border-white/20 text-xs font-semibold"
          >
            Reset Demo Baseline
          </button>
        )}
      </div>

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0f1b2e] p-5">
          <div className="text-xs text-slate-500 dark:text-slate-400">Registered Services</div>
          <div className="text-3xl font-bold mt-2">{o?.services_total ?? '—'}</div>
          <div className="text-xs text-slate-500 mt-1">{o?.live_services ?? 0} live · {o?.simulated_services ?? 0} simulated</div>
        </div>
        <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0f1b2e] p-5">
          <div className="text-xs text-slate-500 dark:text-slate-400">Healthy Services</div>
          <div className="text-3xl font-bold mt-2 text-emerald-500">{o?.healthy ?? '—'}</div>
          <div className="text-xs text-slate-500 mt-1">{o?.degraded ?? 0} degraded · {o?.down ?? 0} down</div>
        </div>
        <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0f1b2e] p-5">
          <div className="text-xs text-slate-500 dark:text-slate-400">Open Incidents</div>
          <div className="text-3xl font-bold mt-2 text-amber-500">{o?.open_incidents ?? '—'}</div>
          <div className="text-xs text-slate-500 mt-1">{o?.spof_count ?? 0} single point(s) of failure</div>
        </div>
        <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0f1b2e] p-5">
          <div className="text-xs text-slate-500 dark:text-slate-400">Unified Readiness Score</div>
          <div className="text-3xl font-bold mt-2 text-blue-500">{o ? `${o.readiness_score}%` : '—'}</div>
          <div className="text-xs text-slate-500 mt-1">Rating: {r?.rating?.toUpperCase() || '—'}</div>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <Panel title="Service Latency Snapshot (ms)" subtitle="Current observed or simulated response latency">
          <div className="h-60">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={chartData}>
                <XAxis dataKey="name" stroke="#94a3b8" fontSize={12} />
                <YAxis stroke="#94a3b8" fontSize={12} />
                <Tooltip />
                <Bar dataKey="latency" fill="#3b82f6" radius={[6, 6, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Panel>

        <Panel title="Readiness & Active Issues" subtitle={r?.disclaimer}>
          <div className="space-y-3">
            {r?.issues.length ? (
              r.issues.map((issue) => (
                <div key={issue} className="p-3 rounded-xl bg-amber-500/10 border border-amber-500/30 text-xs text-amber-700 dark:text-amber-300">
                  {issue}
                </div>
              ))
            ) : (
              <div className="p-4 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-xs text-emerald-700 dark:text-emerald-300">
                All active services healthy and standby capacity ready.
              </div>
            )}
          </div>
        </Panel>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <Panel title="Service Inventory Summary">
          <div className="divide-y divide-slate-200 dark:divide-slate-800">
            {(servicesQ.data || []).map((svc) => (
              <div key={String(svc.id)} className="py-3 flex items-center justify-between gap-3">
                <div>
                  <div className="flex items-center gap-2 font-medium text-sm">
                    <span>{String(svc.name)}</span>
                    <ProvenanceBadge isSimulated={Boolean(svc.is_simulated)} />
                  </div>
                  <div className="text-xs text-slate-500 mt-0.5">
                    {String(svc.provider)} · {String(svc.environment)} · {svc.latency_ms !== null ? `${svc.latency_ms} ms` : 'unavailable'}
                  </div>
                </div>
                <StatusBadge status={String(svc.status)} />
              </div>
            ))}
          </div>
        </Panel>

        <Panel title="Recent Incidents">
          <div className="divide-y divide-slate-200 dark:divide-slate-800">
            {(incidentsQ.data || []).length === 0 ? (
              <p className="text-xs text-slate-500 py-4">No incidents recorded in this organization.</p>
            ) : (
              (incidentsQ.data || []).map((inc) => (
                <div key={String(inc.id)} className="py-3 flex items-center justify-between gap-3">
                  <div>
                    <div className="text-sm font-medium">{String(inc.title)}</div>
                    <div className="text-xs text-slate-500 mt-0.5">
                      {String(inc.severity)} · {new Date(String(inc.created_at)).toLocaleString()}
                    </div>
                  </div>
                  <StatusBadge status={String(inc.status)} />
                </div>
              ))
            )}
          </div>
        </Panel>
      </div>
    </div>
  );
}
