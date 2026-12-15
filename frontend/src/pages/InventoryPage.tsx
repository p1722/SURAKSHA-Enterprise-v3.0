import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { apiFetch } from '../api/client';
import { Panel, ProvenanceBadge, StatusBadge } from '../components/Badges';
import { useAuth } from '../context/AuthContext';

export function InventoryPage() {
  const { hasPermission } = useAuth();
  const queryClient = useQueryClient();
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [form, setForm] = useState({ id: '', name: '', provider: 'simulated-local', kind: 'service', environment: 'staging', criticality: 'medium', depends_on: '', standby_service_id: '' });
  const [connectForm, setConnectForm] = useState({
    id: '',
    name: '',
    check_type: 'http',
    target: 'https://',
    environment: 'production',
    criticality: 'high',
    interval_seconds: 30,
  });
  const [msg, setMsg] = useState('');

  const servicesQ = useQuery({
    queryKey: ['services', search, statusFilter],
    queryFn: () => {
      const params = new URLSearchParams();
      if (search) params.set('search', search);
      if (statusFilter) params.set('status', statusFilter);
      return apiFetch<Array<Record<string, unknown>>>(`/services?${params.toString()}`);
    },
  });

  const integrationsQ = useQuery({
    queryKey: ['integrations'],
    queryFn: () => apiFetch<{ integrations: Array<Record<string, unknown>>; adapter_diagnostics: Record<string, Record<string, unknown>> }>('/discovery/integrations'),
  });

  const addMut = useMutation({
    mutationFn: () =>
      apiFetch('/services', {
        method: 'POST',
        body: JSON.stringify({
          ...form,
          depends_on: form.depends_on ? form.depends_on.split(',').map((s) => s.trim()).filter(Boolean) : [],
          standby_service_id: form.standby_service_id.trim() || null,
          is_simulated: form.provider.startsWith('simulated'),
        }),
      }),
    onSuccess: () => {
      setMsg('Service registered.');
      setForm({ id: '', name: '', provider: 'simulated-local', kind: 'service', environment: 'staging', criticality: 'medium', depends_on: '', standby_service_id: '' });
      queryClient.invalidateQueries({ queryKey: ['services'] });
      queryClient.invalidateQueries({ queryKey: ['dependencies'] });
    },
    onError: (e: Error) => setMsg(e.message),
  });

  const delMut = useMutation({
    mutationFn: (id: string) => apiFetch(`/services/${id}`, { method: 'DELETE' }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['services'] });
      queryClient.invalidateQueries({ queryKey: ['dependencies'] });
    },
    onError: (e: Error) => setMsg(e.message),
  });

  const discoverMut = useMutation({
    mutationFn: (provider: string) =>
      apiFetch<Record<string, unknown>>('/discovery/run', { method: 'POST', body: JSON.stringify({ provider }) }),
    onSuccess: (res: Record<string, unknown>) => {
      setMsg(`Discovery (${res.provider}): ${res.status}${res.message ? ` — ${res.message}` : ''}`);
      queryClient.invalidateQueries({ queryKey: ['services'] });
      queryClient.invalidateQueries({ queryKey: ['integrations'] });
    },
    onError: (e: Error) => setMsg(e.message),
  });

  const connectMut = useMutation({
    mutationFn: () =>
      apiFetch<{ initial_probe: { status: string; message: string } }>('/onboarding/connect-endpoint', {
        method: 'POST',
        body: JSON.stringify(connectForm),
      }),
    onSuccess: (res) => {
      setMsg(`Connected live endpoint! Initial probe: ${res.initial_probe.status} — ${res.initial_probe.message}`);
      setConnectForm({ id: '', name: '', check_type: 'http', target: 'https://', environment: 'production', criticality: 'high', interval_seconds: 30 });
      queryClient.invalidateQueries();
    },
    onError: (e: Error) => setMsg(e.message),
  });

  return (
    <div className="space-y-6">
      {msg && <div className="rounded-xl border border-blue-500/30 bg-blue-500/10 px-4 py-2.5 text-xs">{msg}</div>}

      <Panel
        title="Infrastructure Discovery & Cloud Adapters"
        subtitle="Real local Docker inspection + honest read-only cloud adapter readiness (no fabricated cloud resources)"
      >
        <div className="grid grid-cols-1 md:grid-cols-3 lg:grid-cols-5 gap-3">
          {(integrationsQ.data?.integrations || []).map((item) => (
            <div key={String(item.id)} className="rounded-xl border border-slate-200 dark:border-slate-800 p-4 flex flex-col justify-between gap-3">
              <div>
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold text-xs uppercase">{String(item.provider)}</span>
                  <StatusBadge status={String(item.status)} />
                </div>
                <div className="text-xs font-medium mt-2">{String(item.name)}</div>
                {Boolean(item.last_error) && <div className="text-[11px] text-slate-500 mt-1">{String(item.last_error)}</div>}
              </div>
              {hasPermission('discovery:run') && (
                <button
                  onClick={() => discoverMut.mutate(String(item.provider))}
                  className="w-full py-1.5 rounded-lg bg-slate-100 dark:bg-slate-800 hover:bg-blue-600 hover:text-white text-xs font-medium transition"
                >
                  Run Inspection / Sync
                </button>
              )}
            </div>
          ))}
        </div>
      </Panel>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="lg:col-span-2">
          <Panel
            title="Service & Resource Inventory"
            action={
              <div className="flex gap-2">
                <input
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Search slug or name..."
                  className="rounded-lg border border-slate-300 dark:border-slate-700 bg-transparent px-2.5 py-1 text-xs"
                />
                <select
                  value={statusFilter}
                  onChange={(e) => setStatusFilter(e.target.value)}
                  className="rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-2.5 py-1 text-xs"
                >
                  <option value="">All statuses</option>
                  <option value="healthy">Healthy</option>
                  <option value="degraded">Degraded</option>
                  <option value="down">Down</option>
                  <option value="standby">Standby</option>
                </select>
              </div>
            }
          >
            <div className="divide-y divide-slate-200 dark:divide-slate-800">
              {(servicesQ.data || []).map((svc) => (
                <div key={String(svc.id)} className="py-3 flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <div className="flex items-center gap-2 font-semibold text-sm">
                      <span>{String(svc.name)}</span>
                      <span className="text-xs font-mono text-slate-400">({String(svc.slug)})</span>
                      <ProvenanceBadge isSimulated={Boolean(svc.is_simulated)} />
                    </div>
                    <div className="text-xs text-slate-500 mt-0.5">
                      {String(svc.provider)} · {String(svc.kind)} · {String(svc.environment)} · {String(svc.criticality)} · deps:{' '}
                      {(svc.depends_on as string[]).join(', ') || 'none'}
                      {Boolean(svc.standby_service_id) ? ` · standby: ${String(svc.standby_service_id)}` : ''}
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    <StatusBadge status={String(svc.status)} />
                    {hasPermission('services:write') && (
                      <button
                        onClick={() => delMut.mutate(String(svc.slug))}
                        className="px-2.5 py-1 rounded-lg border border-rose-500/30 text-rose-500 text-xs hover:bg-rose-500/10"
                      >
                        Delete
                      </button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </Panel>
        </div>

        <div className="space-y-6">
          <Panel title="1-Click Connect Live App / Endpoint" subtitle="Registers a LIVE PROBE service and auto-monitors it in background">
            <form
              onSubmit={(e) => {
                e.preventDefault();
                connectMut.mutate();
              }}
              className="space-y-2.5 text-xs"
            >
              <input
                required
                placeholder="Service ID (e.g. prod-api)"
                value={connectForm.id}
                onChange={(e) => setConnectForm({ ...connectForm, id: e.target.value })}
                className="w-full rounded-xl border border-slate-300 dark:border-slate-700 bg-transparent px-3 py-2"
              />
              <input
                required
                placeholder="Display Name (e.g. Company Production API)"
                value={connectForm.name}
                onChange={(e) => setConnectForm({ ...connectForm, name: e.target.value })}
                className="w-full rounded-xl border border-slate-300 dark:border-slate-700 bg-transparent px-3 py-2"
              />
              <div className="grid grid-cols-2 gap-2">
                <select
                  value={connectForm.check_type}
                  onChange={(e) => setConnectForm({ ...connectForm, check_type: e.target.value })}
                  className="rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-2.5 py-2"
                >
                  <option value="http">HTTP URL</option>
                  <option value="tcp">TCP host:port</option>
                  <option value="dns">DNS Domain</option>
                </select>
                <input
                  type="number"
                  min={10}
                  max={3600}
                  value={connectForm.interval_seconds}
                  onChange={(e) => setConnectForm({ ...connectForm, interval_seconds: Number(e.target.value) })}
                  className="rounded-xl border border-slate-300 dark:border-slate-700 bg-transparent px-2.5 py-2"
                  title="Interval seconds"
                />
              </div>
              <input
                required
                placeholder="https://api.yourcompany.com/health or host:port"
                value={connectForm.target}
                onChange={(e) => setConnectForm({ ...connectForm, target: e.target.value })}
                className="w-full rounded-xl border border-slate-300 dark:border-slate-700 bg-transparent px-3 py-2"
              />
              <button
                type="submit"
                disabled={!hasPermission('services:write') || connectMut.isPending}
                className="w-full py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white font-semibold disabled:opacity-50"
              >
                {connectMut.isPending ? 'Probing...' : 'Connect & Run Live Probe'}
              </button>
            </form>
          </Panel>

          <Panel title="Register Manual / Simulated Service" subtitle="Add a custom or simulated dependency component">
            <form
              onSubmit={(e) => {
                e.preventDefault();
                addMut.mutate();
              }}
              className="space-y-3 text-xs"
            >
              <input
                required
                placeholder="Slug ID (e.g. billing-api)"
                value={form.id}
                onChange={(e) => setForm({ ...form, id: e.target.value })}
                className="w-full rounded-xl border border-slate-300 dark:border-slate-700 bg-transparent px-3 py-2"
              />
              <input
                required
                placeholder="Display Name"
                value={form.name}
                onChange={(e) => setForm({ ...form, name: e.target.value })}
                className="w-full rounded-xl border border-slate-300 dark:border-slate-700 bg-transparent px-3 py-2"
              />
              <div className="grid grid-cols-2 gap-2">
                <select
                  value={form.environment}
                  onChange={(e) => setForm({ ...form, environment: e.target.value })}
                  className="rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-2.5 py-2"
                >
                  <option value="staging">staging</option>
                  <option value="development">development</option>
                  <option value="local">local</option>
                  <option value="production">production</option>
                </select>
                <select
                  value={form.criticality}
                  onChange={(e) => setForm({ ...form, criticality: e.target.value })}
                  className="rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-2.5 py-2"
                >
                  <option value="critical">critical</option>
                  <option value="high">high</option>
                  <option value="medium">medium</option>
                  <option value="low">low</option>
                </select>
              </div>
              <input
                placeholder="Depends on (comma-separated slugs, e.g. db,api)"
                value={form.depends_on}
                onChange={(e) => setForm({ ...form, depends_on: e.target.value })}
                className="w-full rounded-xl border border-slate-300 dark:border-slate-700 bg-transparent px-3 py-2"
              />
              <input
                placeholder="Linked Standby Slug (optional, e.g. standby)"
                value={form.standby_service_id}
                onChange={(e) => setForm({ ...form, standby_service_id: e.target.value })}
                className="w-full rounded-xl border border-slate-300 dark:border-slate-700 bg-transparent px-3 py-2"
              />
              <button
                type="submit"
                disabled={!hasPermission('services:write') || addMut.isPending}
                className="w-full py-2.5 rounded-xl bg-blue-600 hover:bg-blue-700 text-white font-semibold disabled:opacity-50"
              >
                Register Service
              </button>
            </form>
          </Panel>
        </div>
      </div>
    </div>
  );
}
