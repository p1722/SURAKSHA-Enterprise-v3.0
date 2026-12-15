import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { apiFetch } from '../api/client';
import { Panel, ProvenanceBadge, StatusBadge } from '../components/Badges';
import { useAuth } from '../context/AuthContext';

export function RecoveryPage() {
  const { session, hasPermission } = useAuth();
  const queryClient = useQueryClient();
  const [selectedService, setSelectedService] = useState('db');
  const [mode, setMode] = useState('failover');
  const [assessment, setAssessment] = useState<Record<string, unknown> | null>(null);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');

  const servicesQ = useQuery({ queryKey: ['services'], queryFn: () => apiFetch<Array<Record<string, unknown>>>('/services') });
  const policiesQ = useQuery({ queryKey: ['policies'], queryFn: () => apiFetch<Array<Record<string, unknown>>>('/policies') });
  const runsQ = useQuery({ queryKey: ['recovery-runs'], queryFn: () => apiFetch<Array<Record<string, unknown>>>('/recovery-runs') });
  const incidentsQ = useQuery({ queryKey: ['incidents'], queryFn: () => apiFetch<Array<Record<string, unknown>>>('/incidents?status=open') });

  const assessMut = useMutation({
    mutationFn: () =>
      apiFetch<Record<string, unknown>>('/recovery', {
        method: 'POST',
        body: JSON.stringify({ service_id: selectedService, mode: 'assess' }),
      }),
    onSuccess: (data) => {
      setError('');
      setAssessment(data);
    },
    onError: (e: Error) => setError(e.message),
  });

  const matchingIncident = (incidentsQ.data || []).find((i) => i.service_slug === selectedService);

  const requestMut = useMutation({
    mutationFn: () =>
      apiFetch<Record<string, unknown>>('/recovery/requests', {
        method: 'POST',
        body: JSON.stringify({
          service_id: selectedService,
          mode,
          incident_id: matchingIncident ? String(matchingIncident.id) : null,
        }),
      }),
    onSuccess: (data) => {
      setError('');
      setMessage(`Recovery request created (${String(data.status)}). Fencing token: ${String(data.fencing_token)}.`);
      queryClient.invalidateQueries();
    },
    onError: (e: Error) => setError(e.message),
  });

  const approveMut = useMutation({
    mutationFn: (runId: string) => apiFetch<Record<string, unknown>>(`/recovery/runs/${runId}/approve`, { method: 'POST' }),
    onSuccess: (data) => {
      setError('');
      setMessage(`Run ${String(data.id)} approved by ${String(data.approved_by)}. Ready to execute.`);
      queryClient.invalidateQueries();
    },
    onError: (e: Error) => setError(e.message),
  });

  const executeMut = useMutation({
    mutationFn: (runId: string) => apiFetch<Record<string, unknown>>(`/recovery/runs/${runId}/execute`, { method: 'POST' }),
    onSuccess: (data) => {
      setError('');
      setMessage(`Execution finished: ${String(data.status)} (${String(data.verification_status)}).`);
      queryClient.invalidateQueries();
    },
    onError: (e: Error) => setError(e.message),
  });

  const rollbackMut = useMutation({
    mutationFn: (runId: string) => apiFetch<Record<string, unknown>>(`/recovery/runs/${runId}/rollback`, { method: 'POST', body: JSON.stringify({ reason: 'Operator UI rollback' }) }),
    onSuccess: (data) => {
      setError('');
      setMessage(`Rolled back from prior snapshot: ${String(data.status)}.`);
      queryClient.invalidateQueries();
    },
    onError: (e: Error) => setError(e.message),
  });

  const policyMut = useMutation({
    mutationFn: ({ id, approval_required }: { id: string; approval_required: boolean }) =>
      apiFetch(`/policies/${id}`, { method: 'PATCH', body: JSON.stringify({ approval_required }) }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['policies'] }),
  });

  return (
    <div className="space-y-6">
      {error && <div className="rounded-xl border border-rose-500/30 bg-rose-500/10 px-4 py-2.5 text-xs text-rose-500">{error}</div>}
      {message && <div className="rounded-xl border border-emerald-500/30 bg-emerald-500/10 px-4 py-2.5 text-xs text-emerald-500">{message}</div>}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <Panel
          title="Two-Person Recovery Intelligence & Orchestration"
          subtitle="Request -> Separate Approver -> Fencing Check -> Live/Provider Verification -> Snapshot Rollback"
        >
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
                    {String(s.name)} [{s.is_simulated ? 'SIMULATED' : 'LIVE'}] ({String(s.status)}) {s.standby_service_id ? `-> standby: ${String(s.standby_service_id)}` : '-> no standby'}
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
              </select>
            </div>
            <div className="flex flex-wrap gap-2 pt-1">
              <button onClick={() => assessMut.mutate()} className="px-4 py-2 rounded-xl bg-blue-600 text-white font-semibold">
                Assess Preconditions
              </button>
              {hasPermission('recovery:execute') && (
                <button onClick={() => requestMut.mutate()} className="px-4 py-2 rounded-xl bg-emerald-600 text-white font-semibold">
                  Request Recovery Run
                </button>
              )}
            </div>
          </div>

          {assessment && (
            <div className="mt-4 p-4 rounded-xl border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-900/70 text-xs space-y-2">
              <div className="flex items-center gap-2 font-bold">
                <span>Linked Standby: {String(assessment.linked_standby_slug || 'None')} · Safe: {assessment.safe_for_execution ? 'YES' : 'NO'}</span>
                <ProvenanceBadge isSimulated={Boolean((assessment.checks as Record<string, boolean> | undefined)?.external_provider_actions_disabled ?? true)} />
              </div>
              {Boolean(assessment.recommendation) && <div>{String(assessment.recommendation)}</div>}
              {Boolean(assessment.checks) && (
                <div className="grid grid-cols-2 gap-1.5 pt-1">
                  {Object.entries(assessment.checks as Record<string, boolean>).map(([k, v]) => (
                    <div key={k} className={v ? 'text-emerald-500' : 'text-rose-500'}>
                      {v ? 'PASS' : 'FAIL'}: {k}
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </Panel>

        <Panel title="Active Recovery Policies" subtitle="Separation of duties, standby link, backup freshness & fencing enforcement">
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
                    {p.approval_required ? '2-Person Approval: Required' : 'Approval: Optional'}
                  </button>
                )}
              </div>
            ))}
          </div>
        </Panel>
      </div>

      <Panel title="Recovery Requests & Orchestration History" subtitle={`Current operator: ${session?.email || 'unknown'}`}>
        <div className="divide-y divide-slate-200 dark:divide-slate-800">
          {(runsQ.data || []).map((r) => (
            <div key={String(r.id)} className="py-3 flex flex-wrap items-center justify-between gap-3 text-xs">
              <div>
                <div className="flex items-center gap-2 font-semibold">
                  <span>{String(r.service_slug)} · {String(r.mode)}</span>
                  <ProvenanceBadge isSimulated={Boolean(r.is_simulated)} />
                  <span className="font-mono text-slate-400">({String(r.fencing_token)})</span>
                </div>
                <div className="text-slate-500 mt-0.5">
                  Requested by: {String(r.requested_by || 'N/A')} · Approved by: {String(r.approved_by || 'pending')} ·{' '}
                  {new Date(String(r.created_at)).toLocaleString()}
                </div>
                {Boolean(r.is_simulated) && (
                  <div className="text-[11px] text-amber-600 dark:text-amber-300 mt-0.5">
                    Simulated recovery verification (reads local simulated_provider_healthy flag; not live cloud failover).
                  </div>
                )}
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <StatusBadge status={String(r.verification_status)} />
                <StatusBadge status={String(r.status)} />
                {r.status === 'pending_approval' && hasPermission('recovery:approve') && (
                  <button
                    onClick={() => approveMut.mutate(String(r.id))}
                    className="px-2.5 py-1 rounded-lg bg-amber-600 text-white font-semibold"
                  >
                    Approve (2nd Operator)
                  </button>
                )}
                {r.status === 'approved' && hasPermission('recovery:execute') && (
                  <button
                    onClick={() => executeMut.mutate(String(r.id))}
                    className="px-2.5 py-1 rounded-lg bg-emerald-600 text-white font-semibold"
                  >
                    Execute & Verify
                  </button>
                )}
                {Boolean(r.pre_recovery_state && Object.keys(r.pre_recovery_state as Record<string, unknown>).length > 0) &&
                  r.mode !== 'rollback' &&
                  hasPermission('recovery:execute') && (
                    <button
                      onClick={() => rollbackMut.mutate(String(r.id))}
                      className="px-2.5 py-1 rounded-lg border border-rose-500/40 text-rose-500 font-semibold"
                    >
                      Rollback to Snapshot
                    </button>
                  )}
              </div>
            </div>
          ))}
        </div>
      </Panel>
    </div>
  );
}
