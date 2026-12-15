import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { apiFetch } from '../api/client';
import { Panel, StatusBadge } from '../components/Badges';
import { useAuth } from '../context/AuthContext';

export function IncidentsPage() {
  const { hasPermission } = useAuth();
  const queryClient = useQueryClient();
  const [sevFilter, setSevFilter] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [selectedId, setSelectedId] = useState('');
  const [rcaText, setRcaText] = useState('');
  const [resNotes, setResNotes] = useState('');
  const [manualTitle, setManualTitle] = useState('');
  const [manualSev, setManualSev] = useState('SEV-2');

  const incidentsQ = useQuery({
    queryKey: ['incidents', sevFilter, statusFilter],
    queryFn: () => {
      const params = new URLSearchParams();
      if (sevFilter) params.set('severity', sevFilter);
      if (statusFilter) params.set('status', statusFilter);
      return apiFetch<Array<Record<string, unknown>>>(`/incidents?${params.toString()}`);
    },
  });

  const transitionMut = useMutation({
    mutationFn: ({ id, payload }: { id: string; payload: Record<string, unknown> }) =>
      apiFetch(`/incidents/${id}`, { method: 'PATCH', body: JSON.stringify(payload) }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['incidents'] }),
  });

  const createMut = useMutation({
    mutationFn: () =>
      apiFetch('/incidents', {
        method: 'POST',
        body: JSON.stringify({ title: manualTitle, severity: manualSev, summary: 'Manually declared incident' }),
      }),
    onSuccess: () => {
      setManualTitle('');
      queryClient.invalidateQueries({ queryKey: ['incidents'] });
    },
  });

  const selected = (incidentsQ.data || []).find((i) => String(i.id) === selectedId) || (incidentsQ.data || [])[0];

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="lg:col-span-2">
          <Panel
            title="Incident Command Center"
            action={
              <div className="flex gap-2">
                <select
                  value={sevFilter}
                  onChange={(e) => setSevFilter(e.target.value)}
                  className="rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-2.5 py-1 text-xs"
                >
                  <option value="">All Severities</option>
                  <option value="SEV-1">SEV-1</option>
                  <option value="SEV-2">SEV-2</option>
                  <option value="SEV-3">SEV-3</option>
                  <option value="SEV-4">SEV-4</option>
                </select>
                <select
                  value={statusFilter}
                  onChange={(e) => setStatusFilter(e.target.value)}
                  className="rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-2.5 py-1 text-xs"
                >
                  <option value="">All Statuses</option>
                  <option value="open">Open</option>
                  <option value="acknowledged">Acknowledged</option>
                  <option value="investigating">Investigating</option>
                  <option value="resolved">Resolved</option>
                </select>
              </div>
            }
          >
            <div className="divide-y divide-slate-200 dark:divide-slate-800">
              {(incidentsQ.data || []).length === 0 ? (
                <p className="text-xs text-slate-500 py-4">No incidents matching current filters.</p>
              ) : (
                (incidentsQ.data || []).map((inc) => (
                  <div
                    key={String(inc.id)}
                    onClick={() => {
                      setSelectedId(String(inc.id));
                      setRcaText(String(inc.root_cause || ''));
                      setResNotes(String(inc.resolution_notes || ''));
                    }}
                    className={`py-3 px-2 rounded-lg cursor-pointer flex flex-wrap items-center justify-between gap-3 hover:bg-slate-100/60 dark:hover:bg-slate-800/40 ${
                      selected && String(selected.id) === String(inc.id) ? 'bg-blue-500/10' : ''
                    }`}
                  >
                    <div>
                      <div className="text-sm font-semibold">{String(inc.title)}</div>
                      <div className="text-xs text-slate-500 mt-0.5">
                        {String(inc.severity)} · {inc.service_slug ? `service: ${String(inc.service_slug)}` : 'manual'} ·{' '}
                        {new Date(String(inc.created_at)).toLocaleString()}
                      </div>
                    </div>
                    <div className="flex items-center gap-2">
                      <StatusBadge status={String(inc.status)} />
                      {hasPermission('incidents:write') && inc.status === 'open' && (
                        <button
                          onClick={(e) => {
                            e.stopPropagation();
                            transitionMut.mutate({ id: String(inc.id), payload: { status: 'acknowledged' } });
                          }}
                          className="px-2.5 py-1 rounded-lg bg-amber-500/20 text-amber-500 text-xs font-medium"
                        >
                          Acknowledge
                        </button>
                      )}
                      {hasPermission('incidents:write') && inc.status !== 'resolved' && inc.status !== 'closed' && (
                        <button
                          onClick={(e) => {
                            e.stopPropagation();
                            transitionMut.mutate({ id: String(inc.id), payload: { status: 'resolved', note: 'Resolved from command panel' } });
                          }}
                          className="px-2.5 py-1 rounded-lg bg-emerald-500/20 text-emerald-500 text-xs font-medium"
                        >
                          Resolve
                        </button>
                      )}
                    </div>
                  </div>
                ))
              )}
            </div>
          </Panel>
        </div>

        <div className="space-y-6">
          <Panel title="Declare Manual Incident">
            <form
              onSubmit={(e) => {
                e.preventDefault();
                createMut.mutate();
              }}
              className="space-y-3 text-xs"
            >
              <input
                required
                placeholder="Incident title"
                value={manualTitle}
                onChange={(e) => setManualTitle(e.target.value)}
                className="w-full rounded-xl border border-slate-300 dark:border-slate-700 bg-transparent px-3 py-2"
              />
              <select
                value={manualSev}
                onChange={(e) => setManualSev(e.target.value)}
                className="w-full rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-3 py-2"
              >
                <option value="SEV-1">SEV-1 (Critical)</option>
                <option value="SEV-2">SEV-2 (High)</option>
                <option value="SEV-3">SEV-3 (Medium)</option>
                <option value="SEV-4">SEV-4 (Low)</option>
              </select>
              <button
                type="submit"
                disabled={!hasPermission('incidents:write')}
                className="w-full py-2 rounded-xl bg-rose-600 text-white font-semibold disabled:opacity-50"
              >
                Declare Incident
              </button>
            </form>
          </Panel>

          {selected && (
            <Panel title="Root Cause & Timeline" subtitle={String(selected.title)}>
              <div className="space-y-3 text-xs">
                <textarea
                  rows={2}
                  placeholder="Root cause analysis..."
                  value={rcaText}
                  onChange={(e) => setRcaText(e.target.value)}
                  className="w-full rounded-xl border border-slate-300 dark:border-slate-700 bg-transparent p-2.5"
                />
                <textarea
                  rows={2}
                  placeholder="Resolution notes..."
                  value={resNotes}
                  onChange={(e) => setResNotes(e.target.value)}
                  className="w-full rounded-xl border border-slate-300 dark:border-slate-700 bg-transparent p-2.5"
                />
                {hasPermission('incidents:write') && (
                  <button
                    onClick={() =>
                      transitionMut.mutate({
                        id: String(selected.id),
                        payload: { root_cause: rcaText, resolution_notes: resNotes, note: 'Updated RCA / resolution notes' },
                      })
                    }
                    className="w-full py-2 rounded-xl bg-blue-600 text-white font-semibold"
                  >
                    Save Investigation Record
                  </button>
                )}
                <div className="pt-2 border-t border-slate-200 dark:border-slate-800 space-y-2 max-h-48 overflow-y-auto">
                  {((selected.timeline as Array<Record<string, unknown>>) || []).map((ev) => (
                    <div key={String(ev.id)} className="text-[11px]">
                      <span className="font-semibold text-blue-400">{String(ev.event_type)}</span> · {String(ev.actor)} — {String(ev.message)}
                    </div>
                  ))}
                </div>
              </div>
            </Panel>
          )}
        </div>
      </div>
    </div>
  );
}
