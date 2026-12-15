import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { apiFetch, downloadProtectedFile } from '../api/client';
import { Panel, StatusBadge } from '../components/Badges';
import { useAuth } from '../context/AuthContext';

export function AuditReportsPage() {
  const { hasPermission } = useAuth();
  const queryClient = useQueryClient();
  const [chForm, setChForm] = useState({ channel_type: 'slack', name: 'SRE Slack Alerts', target: '', min_severity: 'SEV-2' });

  const analyticsQ = useQuery({ queryKey: ['analytics'], queryFn: () => apiFetch<Record<string, number>>('/analytics/summary') });
  const auditQ = useQuery({ queryKey: ['audit'], queryFn: () => apiFetch<Array<Record<string, unknown>>>('/audit?limit=40') });
  const channelsQ = useQuery({ queryKey: ['channels'], queryFn: () => apiFetch<Array<Record<string, unknown>>>('/notifications/channels') });

  const addChannelMut = useMutation({
    mutationFn: () => apiFetch('/notifications/channels', { method: 'POST', body: JSON.stringify(chForm) }),
    onSuccess: () => {
      setChForm({ channel_type: 'slack', name: 'SRE Slack Alerts', target: '', min_severity: 'SEV-2' });
      queryClient.invalidateQueries({ queryKey: ['channels'] });
    },
  });

  const a = analyticsQ.data;

  return (
    <div className="space-y-6">
      <Panel
        title="SRE Analytics & Compliance Exports"
        action={
          hasPermission('analytics:export') && (
            <div className="flex gap-2">
              <button
                onClick={() => downloadProtectedFile('/analytics/export/incidents.csv', 'suraksha-incidents.csv')}
                className="px-3 py-1.5 rounded-lg bg-blue-600 text-white text-xs font-medium"
              >
                Export CSV
              </button>
              <button
                onClick={() => downloadProtectedFile('/analytics/export/report.pdf', 'suraksha-resilience-report.pdf')}
                className="px-3 py-1.5 rounded-lg bg-emerald-600 text-white text-xs font-medium"
              >
                Export PDF Report
              </button>
            </div>
          )
        }
      >
        <div className="grid grid-cols-2 md:grid-cols-4 gap-4 text-xs">
          <div className="p-3.5 rounded-xl bg-slate-100 dark:bg-slate-900">
            <div className="text-slate-500">Availability</div>
            <div className="text-xl font-bold mt-1">{a?.availability_pct ?? '—'}%</div>
          </div>
          <div className="p-3.5 rounded-xl bg-slate-100 dark:bg-slate-900">
            <div className="text-slate-500">MTTD / MTTR</div>
            <div className="text-xl font-bold mt-1">{a ? `${a.mttd_minutes}m / ${a.mttr_minutes}m` : '—'}</div>
          </div>
          <div className="p-3.5 rounded-xl bg-slate-100 dark:bg-slate-900">
            <div className="text-slate-500">Actual RTO / RPO</div>
            <div className="text-xl font-bold mt-1">{a ? `${a.actual_rto_seconds}s / ${a.actual_rpo_seconds ?? 0}s` : '—'}</div>
          </div>
          <div className="p-3.5 rounded-xl bg-slate-100 dark:bg-slate-900">
            <div className="text-slate-500">Recovery Success Rate</div>
            <div className="text-xl font-bold mt-1">{a?.recovery_success_rate_pct ?? '—'}%</div>
          </div>
        </div>
      </Panel>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <Panel title="Notification Channels">
          <div className="space-y-2 mb-4">
            {(channelsQ.data || []).map((c) => (
              <div key={String(c.id)} className="p-2.5 rounded-xl border border-slate-200 dark:border-slate-800 text-xs flex justify-between">
                <span>
                  <b>{String(c.name)}</b> ({String(c.channel_type)} · {String(c.min_severity)})
                </span>
                <StatusBadge status={c.enabled ? 'ready' : 'disabled'} />
              </div>
            ))}
          </div>
          {hasPermission('notifications:manage') && (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                addChannelMut.mutate();
              }}
              className="space-y-2.5 text-xs"
            >
              <select
                value={chForm.channel_type}
                onChange={(e) => setChForm({ ...chForm, channel_type: e.target.value })}
                className="w-full rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-3 py-2"
              >
                <option value="slack">Slack Webhook</option>
                <option value="teams">Microsoft Teams Webhook</option>
                <option value="webhook">Generic HTTP Webhook</option>
                <option value="email">SMTP Email</option>
              </select>
              <input
                required
                placeholder="Channel Name"
                value={chForm.name}
                onChange={(e) => setChForm({ ...chForm, name: e.target.value })}
                className="w-full rounded-xl border border-slate-300 dark:border-slate-700 bg-transparent px-3 py-2"
              />
              <input
                required
                placeholder="https://hooks.slack.com/... or email"
                value={chForm.target}
                onChange={(e) => setChForm({ ...chForm, target: e.target.value })}
                className="w-full rounded-xl border border-slate-300 dark:border-slate-700 bg-transparent px-3 py-2"
              />
              <button type="submit" className="w-full py-2 rounded-xl bg-blue-600 text-white font-semibold">
                Add Channel
              </button>
            </form>
          )}
        </Panel>

        <div className="lg:col-span-2">
          <Panel title="Immutable Organization Audit Trail">
            <div className="divide-y divide-slate-200 dark:divide-slate-800 max-h-96 overflow-y-auto">
              {(auditQ.data || []).map((ev) => (
                <div key={String(ev.id)} className="py-2.5 flex flex-wrap items-center justify-between gap-2 text-xs">
                  <div>
                    <span className="font-semibold text-blue-500">{String(ev.action)}</span> ·{' '}
                    <span className="text-slate-500">{String(ev.actor)}</span>
                  </div>
                  <span className="text-slate-400">{new Date(String(ev.created_at)).toLocaleString()}</span>
                </div>
              ))}
            </div>
          </Panel>
        </div>
      </div>
    </div>
  );
}
