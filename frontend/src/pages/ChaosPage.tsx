import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { apiFetch } from '../api/client';
import { Panel, StatusBadge } from '../components/Badges';
import { useAuth } from '../context/AuthContext';

const SCENARIOS = [
  'api_failure',
  'service_termination',
  'db_unavailable',
  'network_latency',
  'packet_loss',
  'dns_failure',
  'storage_unavailable',
  'dependency_failure',
];

export function ChaosPage() {
  const { hasPermission } = useAuth();
  const queryClient = useQueryClient();
  const [serviceId, setServiceId] = useState('api');
  const [scenario, setScenario] = useState('api_failure');
  const [approval, setApproval] = useState(false);
  const [feedback, setFeedback] = useState('');

  const servicesQ = useQuery({ queryKey: ['services'], queryFn: () => apiFetch<Array<Record<string, unknown>>>('/services') });
  const expsQ = useQuery({ queryKey: ['chaos'], queryFn: () => apiFetch<Array<Record<string, unknown>>>('/chaos/experiments') });

  const launchMut = useMutation({
    mutationFn: () => apiFetch('/chaos/experiments', { method: 'POST', body: JSON.stringify({ service_id: serviceId, scenario, approval, duration_seconds: 30 }) }),
    onSuccess: () => {
      setFeedback('Local chaos experiment launched and correlated incident created.');
      setApproval(false);
      queryClient.invalidateQueries();
    },
    onError: (e: Error) => setFeedback(e.message),
  });

  const stopMut = useMutation({
    mutationFn: (id: string) => apiFetch(`/chaos/experiments/${id}/terminate`, { method: 'POST' }),
    onSuccess: () => {
      setFeedback('Chaos experiment terminated and target restored.');
      queryClient.invalidateQueries();
    },
  });

  return (
    <div className="space-y-6">
      {feedback && <div className="rounded-xl border border-amber-500/30 bg-amber-500/10 px-4 py-2.5 text-xs">{feedback}</div>}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <Panel title="Controlled Local Chaos Injection" subtitle="Production services are locked out by safety guardrails">
          <div className="space-y-3 text-xs">
            <select
              value={serviceId}
              onChange={(e) => setServiceId(e.target.value)}
              className="w-full rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-3 py-2"
            >
              {(servicesQ.data || [])
                .filter((s) => s.status !== 'standby')
                .map((s) => (
                  <option key={String(s.slug)} value={String(s.slug)}>
                    {String(s.name)} ({String(s.environment)})
                  </option>
                ))}
            </select>
            <select
              value={scenario}
              onChange={(e) => setScenario(e.target.value)}
              className="w-full rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-3 py-2"
            >
              {SCENARIOS.map((sc) => (
                <option key={sc} value={sc}>
                  {sc}
                </option>
              ))}
            </select>
            <label className="flex items-center gap-2">
              <input type="checkbox" checked={approval} onChange={(e) => setApproval(e.target.checked)} />
              Confirm local sandbox chaos approval
            </label>
            <button
              disabled={!hasPermission('chaos:run') || launchMut.isPending}
              onClick={() => launchMut.mutate()}
              className="w-full py-2.5 rounded-xl bg-rose-600 text-white font-semibold disabled:opacity-50"
            >
              Launch Chaos Experiment
            </button>
          </div>
        </Panel>

        <div className="lg:col-span-2">
          <Panel title="Experiment History & Safe Termination">
            <div className="divide-y divide-slate-200 dark:divide-slate-800">
              {(expsQ.data || []).length === 0 ? (
                <p className="text-xs text-slate-500 py-4">No chaos experiments recorded yet.</p>
              ) : (
                (expsQ.data || []).map((e) => (
                  <div key={String(e.id)} className="py-3 flex flex-wrap items-center justify-between gap-3 text-xs">
                    <div>
                      <div className="font-semibold">{String(e.scenario)} · env: {String(e.environment)}</div>
                      <div className="text-slate-500 mt-0.5">
                        Approved by {String(e.approved_by)} · {new Date(String(e.created_at)).toLocaleString()}
                      </div>
                    </div>
                    <div className="flex items-center gap-2">
                      <StatusBadge status={String(e.status)} />
                      {hasPermission('chaos:run') && e.status === 'running' && (
                        <button
                          onClick={() => stopMut.mutate(String(e.id))}
                          className="px-3 py-1 rounded-lg bg-emerald-600 text-white font-medium"
                        >
                          Terminate & Restore
                        </button>
                      )}
                    </div>
                  </div>
                ))
              )}
            </div>
          </Panel>
        </div>
      </div>
    </div>
  );
}
