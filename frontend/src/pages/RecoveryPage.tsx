import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { apiFetch } from '../api/client';
import { Panel, StatusBadge } from '../components/Badges';
import { useAuth } from '../context/AuthContext';

export function RecoveryPage() {
  const { hasPermission } = useAuth();
  const queryClient = useQueryClient();
  const [selectedService, setSelectedService] = useState('api');
  const [mode, setMode] = useState('failover');
  const [result, setResult] = useState<Record<string, unknown> | null>(null);
  const [error, setError] = useState('');

  const servicesQ = useQuery({ queryKey: ['services'], queryFn: () => apiFetch<Array<Record<string, unknown>>>('/services') });
  const policiesQ = useQuery({ queryKey: ['policies'], queryFn: () => apiFetch<Array<Record<string, unknown>>>('/policies') });
  const runsQ = useQuery({ queryKey: ['recovery-runs'], queryFn: () => apiFetch<Array<Record<string, unknown>>>('/recovery-runs') });
  const incidentsQ = useQuery({ queryKey: ['incidents'], queryFn: () => apiFetch<Array<Record<string, unknown>>>('/incidents?status=open') });

  const recoverMut = useMutation({
    mutationFn: (payload: Record<string, unknown>) => apiFetch<Record<string, unknown>>('/recovery', { method: 'POST', body: JSON.stringify(payload) }),
    onSuccess: (data) => {
      setError('');
      setResult(data);
      queryClient.invalidateQueries();
    },
    onError: (e: Error) => setError(e.message),
  });

  const policyMut = useMutation({
    mutationFn: ({ id, approval_required }: { id: string; approval_required: boolean }) =>
      apiFetch(`/policies/${id}`, { method: 'PATCH', body: JSON.stringify({ approval_required }) }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['policies'] }),
  });

  const matchingIncident = (incidentsQ.data || []).find((i) => i.service_slug === selectedService);

  return (
    <div className="space-y-6">
      {error && <div className="rounded-xl border border-rose-500/30 bg-rose-500/10 px-4 py-2.5 text-xs text-rose-500">{error}</div>}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <Panel title="Recovery Intelligence & Orchestration" subtitle="Fenced, idempotent, verification-gated local recovery workflows">
          <div className="space-y-3 text-xs">
            <div>
              <label className="block font-medium mb-1">Target Service</label>
              <select
                value={selectedService}
                onChange={(e) => setSelectedService(e.target.value)}
                className="w-full rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-3 py-2"
              >
                {(servicesQ.data || []).map((s) => (
                  <option key={String(s.slug)} value={String(s.slug)}>
                    {String(s.name)} ({String(s.status)})
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block font-medium mb-1">Orchestration Action</label>
              <select
                value={mode}
                onChange={(e) => setMode(e.target.value)}
                className="w-full rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-3 py-2"
              >
                <option value="failover">Local Failover</option>
                <option value="traffic_shift">Traffic Shift</option>
                <option value="failback">Local Failback</option>
                <option value="isolate">Service Isolation</option>
                <option value="rollback">Rollback Recovery</option>
              </select>
            </div>
            <div className="flex flex-wrap gap-2 pt-1">
              <button
                onClick={() => recoverMut.mutate({ service_id: selectedService, mode: 'assess' })}
                className="px-4 py-2 rounded-xl bg-blue-600 text-white font-semibold"
              >
                Assess Preconditions
              </button>
              {hasPermission('recovery:execute') && (
                <button
                  onClick={() => {
                    if (confirm(`Approve and execute local '${mode}' on '${selectedService}'?`)) {
                      recoverMut.mutate({
                        service_id: selectedService,
                        mode,
                        approval: true,
                        incident_id: matchingIncident ? String(matchingIncident.id) : null,
                      });
                    }
                  }}
                  className="px-4 py-2 rounded-xl bg-emerald-600 text-white font-semibold"
                >
                  Approve & Execute Local Workflow
                </button>
              )}
            </div>
          </div>

          {result && (
            <div className="mt-4 p-4 rounded-xl border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-900/70 text-xs space-y-2">
              <div className="font-bold">
                Status: {String(result.status)} · Fencing: <span className="font-mono">{String(result.fencing_token)}</span>
              </div>
              {Boolean(result.recommendation) && <div>{String(result.recommendation)}</div>}
              {Boolean(result.checks) && (
                <div className="grid grid-cols-2 gap-1.5 pt-1">
                  {Object.entries(result.checks as Record<string, boolean>).map(([k, v]) => (
                    <div key={k} className={v ? 'text-emerald-500' : 'text-rose-500'}>
                      {v ? 'PASS' : 'FAIL'}: {k}
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </Panel>

        <Panel title="Active Recovery Policies" subtitle="Split-brain fencing and approval enforcement">
          <div className="space-y-3">
            {(policiesQ.data || []).map((p) => (
              <div key={String(p.id)} className="p-3.5 rounded-xl border border-slate-200 dark:border-slate-800 flex items-start justify-between gap-3">
                <div>
                  <div className="text-sm font-semibold">{String(p.name)}</div>
                  <div className="text-xs text-slate-500 mt-1">{String(p.description)}</div>
                  <div className="text-[11px] text-slate-400 mt-1">
                    Max replication lag: {String(p.max_replication_lag_sec)}s · Max backup age: {String(p.max_backup_age_hours)}h
                  </div>
                </div>
                {hasPermission('recovery:approve') && (
                  <button
                    onClick={() => policyMut.mutate({ id: String(p.id), approval_required: !p.approval_required })}
                    className="px-2.5 py-1 rounded-lg border border-slate-300 dark:border-slate-700 text-xs shrink-0"
                  >
                    {p.approval_required ? 'Approval: Required' : 'Approval: Optional'}
                  </button>
                )}
              </div>
            ))}
          </div>
        </Panel>
      </div>

      <Panel title="Recovery Orchestration Audit History">
        <div className="divide-y divide-slate-200 dark:divide-slate-800">
          {(runsQ.data || []).map((r) => (
            <div key={String(r.id)} className="py-3 flex flex-wrap items-center justify-between gap-3 text-xs">
              <div>
                <div className="font-semibold">
                  {String(r.service_slug)} · {String(r.mode)} <span className="font-mono text-slate-400">({String(r.fencing_token)})</span>
                </div>
                <div className="text-slate-500 mt-0.5">
                  Approved by: {String(r.approved_by || 'N/A')} · {new Date(String(r.created_at)).toLocaleString()}
                </div>
              </div>
              <div className="flex items-center gap-2">
                <StatusBadge status={String(r.verification_status)} />
                <StatusBadge status={String(r.status)} />
              </div>
            </div>
          ))}
        </div>
      </Panel>
    </div>
  );
}
