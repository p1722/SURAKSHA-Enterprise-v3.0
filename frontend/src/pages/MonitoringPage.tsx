import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { apiFetch } from '../api/client';
import { Panel, StatusBadge } from '../components/Badges';
import { useAuth } from '../context/AuthContext';

export function MonitoringPage() {
  const { hasPermission } = useAuth();
  const queryClient = useQueryClient();
  const [selectedService, setSelectedService] = useState('api');
  const [form, setForm] = useState({ service_id: 'api', check_type: 'http', target: 'http://127.0.0.1:8000/api/v1/health', latency_threshold_ms: 1000 });
  const [lastResult, setLastResult] = useState('');

  const servicesQ = useQuery({ queryKey: ['services'], queryFn: () => apiFetch<Array<Record<string, unknown>>>('/services') });
  const checksQ = useQuery({ queryKey: ['monitor-checks'], queryFn: () => apiFetch<Array<Record<string, unknown>>>('/monitoring/checks') });
  const schedQ = useQuery({
    queryKey: ['scheduler-status'],
    queryFn: () => apiFetch<{ running: boolean; last_tick_at: string | null; total_cycles: number; last_executed_count: number }>('/monitoring/scheduler/status'),
    refetchInterval: 10000,
  });
  const metricsQ = useQuery({
    queryKey: ['metrics', selectedService],
    queryFn: () => apiFetch<Array<Record<string, unknown>>>(`/metrics/${selectedService}?limit=30`),
    enabled: Boolean(selectedService),
  });

  const createMut = useMutation({
    mutationFn: () => apiFetch('/monitoring/checks', { method: 'POST', body: JSON.stringify(form) }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['monitor-checks'] });
      setLastResult('Monitor check created.');
    },
  });

  const runMut = useMutation({
    mutationFn: (id: string) => apiFetch<Record<string, unknown>>(`/monitoring/checks/${id}/run`, { method: 'POST' }),
    onSuccess: (res) => {
      setLastResult(`Probe ${res.service_slug}: ${res.status} — ${res.message}`);
      queryClient.invalidateQueries();
    },
  });

  const runDueMut = useMutation({
    mutationFn: () => apiFetch<{ executed: number }>('/monitoring/run-due?force=true', { method: 'POST' }),
    onSuccess: (res) => {
      setLastResult(`Executed ${res.executed} monitor check(s).`);
      queryClient.invalidateQueries();
    },
  });

  const chartData = [...(metricsQ.data || [])]
    .reverse()
    .map((m) => ({
      time: new Date(String(m.observed_at)).toLocaleTimeString(),
      latency: Number(m.latency_ms ?? 0),
      errorRate: Number(m.error_rate_pct ?? 0),
    }));

  return (
    <div className="space-y-6">
      {lastResult && <div className="rounded-xl border border-emerald-500/30 bg-emerald-500/10 px-4 py-2.5 text-xs">{lastResult}</div>}

      <Panel
        title="Automatic Background Monitoring Scheduler"
        subtitle={`Status: ${schedQ.data?.running ? 'RUNNING' : 'STOPPED'} · Cycles: ${schedQ.data?.total_cycles ?? 0} · Last tick: ${schedQ.data?.last_tick_at ? new Date(schedQ.data.last_tick_at).toLocaleTimeString() : 'pending'}`}
        action={
          hasPermission('monitoring:write') && (
            <button onClick={() => runDueMut.mutate()} className="px-3.5 py-1.5 rounded-lg bg-emerald-600 text-white text-xs font-semibold hover:bg-emerald-700">
              Run All Enabled Probes Now
            </button>
          )
        }
      >
        <div className="text-xs text-slate-500 dark:text-slate-400 space-y-2">
          <div>Enabled checks execute automatically in the background based on each check&apos;s configured interval.</div>
          <div className="rounded-xl bg-slate-100 dark:bg-slate-900 p-3 font-mono text-[11px] overflow-x-auto">
            {`curl -X POST ${window.location.origin}/api/v1/ingest/alert -H "X-API-Key: srk_YOUR_ORG_KEY" -H "Content-Type: application/json" -d '{"service_slug":"prod-api","status":"down","severity":"SEV-1","title":"High 5xx rate","source":"prometheus-alertmanager"}'`}
          </div>
        </div>
      </Panel>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="lg:col-span-2">
          <Panel title="Configured Active Health Probes" subtitle="Real HTTP, TCP, DNS, and database connectivity probes">
            <div className="divide-y divide-slate-200 dark:divide-slate-800">
              {(checksQ.data || []).map((c) => (
                <div key={String(c.id)} className="py-3 flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <div className="text-sm font-semibold">
                      [{String(c.check_type).toUpperCase()}] {String(c.service_slug)} → <span className="font-mono text-xs">{String(c.target)}</span>
                    </div>
                    <div className="text-xs text-slate-500 mt-0.5">
                      {c.last_message ? String(c.last_message) : 'Not executed yet'} · threshold {String(c.latency_threshold_ms)} ms
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    <StatusBadge status={String(c.last_status)} />
                    {hasPermission('monitoring:write') && (
                      <button
                        onClick={() => runMut.mutate(String(c.id))}
                        className="px-3 py-1 rounded-lg bg-blue-600 text-white text-xs font-medium hover:bg-blue-700"
                      >
                        Run Probe
                      </button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </Panel>
        </div>

        <Panel title="Add Monitor Check">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              createMut.mutate();
            }}
            className="space-y-3 text-xs"
          >
            <select
              value={form.service_id}
              onChange={(e) => setForm({ ...form, service_id: e.target.value })}
              className="w-full rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-3 py-2"
            >
              {(servicesQ.data || []).map((s) => (
                <option key={String(s.slug)} value={String(s.slug)}>
                  {String(s.name)} ({String(s.slug)})
                </option>
              ))}
            </select>
            <select
              value={form.check_type}
              onChange={(e) => setForm({ ...form, check_type: e.target.value })}
              className="w-full rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-3 py-2"
            >
              <option value="http">HTTP</option>
              <option value="tcp">TCP</option>
              <option value="dns">DNS</option>
              <option value="database">Database</option>
            </select>
            <input
              required
              value={form.target}
              onChange={(e) => setForm({ ...form, target: e.target.value })}
              placeholder="http://127.0.0.1:8000/api/v1/health or localhost:8000"
              className="w-full rounded-xl border border-slate-300 dark:border-slate-700 bg-transparent px-3 py-2"
            />
            <button
              type="submit"
              disabled={!hasPermission('monitoring:write')}
              className="w-full py-2 rounded-xl bg-blue-600 text-white font-semibold disabled:opacity-50"
            >
              Create Probe
            </button>
          </form>
        </Panel>
      </div>

      <Panel
        title="Service Telemetry Time Series"
        action={
          <select
            value={selectedService}
            onChange={(e) => setSelectedService(e.target.value)}
            className="rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-3 py-1.5 text-xs"
          >
            {(servicesQ.data || []).map((s) => (
              <option key={String(s.slug)} value={String(s.slug)}>
                {String(s.name)}
              </option>
            ))}
          </select>
        }
      >
        <div className="h-64">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={chartData}>
              <XAxis dataKey="time" stroke="#94a3b8" fontSize={11} />
              <YAxis stroke="#94a3b8" fontSize={11} />
              <Tooltip />
              <Line type="monotone" dataKey="latency" stroke="#3b82f6" strokeWidth={2} name="Latency (ms)" />
              <Line type="monotone" dataKey="errorRate" stroke="#f43f5e" strokeWidth={2} name="Error %" />
            </LineChart>
          </ResponsiveContainer>
        </div>
      </Panel>
    </div>
  );
}
