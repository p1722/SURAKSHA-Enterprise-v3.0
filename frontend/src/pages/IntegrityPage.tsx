import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { apiFetch } from '../api/client';
import { Panel, StatusBadge } from '../components/Badges';
import { useAuth } from '../context/AuthContext';

export function IntegrityPage() {
  const { hasPermission } = useAuth();
  const queryClient = useQueryClient();
  const [snapName, setSnapName] = useState('pg-manual-snap');
  const [amountCents, setAmountCents] = useState(2500);

  const backupsQ = useQuery({ queryKey: ['backups'], queryFn: () => apiFetch<Array<Record<string, unknown>>>('/integrity/backups') });
  const ledgerQ = useQuery({ queryKey: ['ledger'], queryFn: () => apiFetch<Array<Record<string, unknown>>>('/integrity/ledger') });
  const reconcileQ = useQuery({ queryKey: ['reconcile'], queryFn: () => apiFetch<{ transactions_checked: number; consistent: boolean; net_balance_cents: number }>('/integrity/reconcile') });

  const createBackupMut = useMutation({
    mutationFn: () => apiFetch('/integrity/backups', { method: 'POST', body: JSON.stringify({ service_id: 'db', snapshot_name: snapName, size_mb: 512, rpo_seconds: 60 }) }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['backups'] }),
  });

  const drillMut = useMutation({
    mutationFn: (id: string) => apiFetch(`/integrity/backups/${id}/restore-drill`, { method: 'POST' }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['backups'] }),
  });

  const txMut = useMutation({
    mutationFn: () => apiFetch('/integrity/ledger', { method: 'POST', body: JSON.stringify({ account_id: 'acct-ops', amount_cents: Number(amountCents) }) }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['ledger'] });
      queryClient.invalidateQueries({ queryKey: ['reconcile'] });
    },
  });

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <Panel
          title="Backup Snapshots & Restore Drills"
          action={
            hasPermission('integrity:manage') && (
              <div className="flex gap-2">
                <input
                  value={snapName}
                  onChange={(e) => setSnapName(e.target.value)}
                  className="rounded-lg border border-slate-300 dark:border-slate-700 bg-transparent px-2.5 py-1 text-xs"
                />
                <button onClick={() => createBackupMut.mutate()} className="px-3 py-1 rounded-lg bg-blue-600 text-white text-xs font-medium">
                  Create Snapshot
                </button>
              </div>
            )
          }
        >
          <div className="divide-y divide-slate-200 dark:divide-slate-800">
            {(backupsQ.data || []).map((b) => (
              <div key={String(b.id)} className="py-3 flex flex-wrap items-center justify-between gap-2 text-xs">
                <div>
                  <div className="font-semibold">{String(b.snapshot_name)} · {String(b.size_mb)} MB</div>
                  <div className="font-mono text-[10px] text-slate-400">SHA256: {String(b.checksum_sha256).slice(0, 20)}... · RPO {String(b.rpo_seconds)}s</div>
                </div>
                <div className="flex items-center gap-2">
                  <StatusBadge status={b.restore_tested ? 'verified' : 'pending'} />
                  {hasPermission('integrity:manage') && (
                    <button onClick={() => drillMut.mutate(String(b.id))} className="px-2.5 py-1 rounded-lg border border-slate-300 dark:border-slate-700">
                      Run Restore Drill
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        </Panel>

        <Panel
          title="Transaction-Safe Reconciliation Ledger"
          subtitle={`Checked: ${reconcileQ.data?.transactions_checked ?? 0} · Consistent: ${reconcileQ.data?.consistent ? 'YES' : 'NO'} · Net: $${((reconcileQ.data?.net_balance_cents ?? 0) / 100).toFixed(2)}`}
          action={
            hasPermission('integrity:manage') && (
              <div className="flex gap-2">
                <input
                  type="number"
                  value={amountCents}
                  onChange={(e) => setAmountCents(Number(e.target.value))}
                  className="w-24 rounded-lg border border-slate-300 dark:border-slate-700 bg-transparent px-2 py-1 text-xs"
                />
                <button onClick={() => txMut.mutate()} className="px-3 py-1 rounded-lg bg-emerald-600 text-white text-xs font-medium">
                  Record Tx
                </button>
              </div>
            )
          }
        >
          <div className="divide-y divide-slate-200 dark:divide-slate-800">
            {(ledgerQ.data || []).slice(0, 8).map((t) => (
              <div key={String(t.id)} className="py-2.5 flex items-center justify-between text-xs">
                <div>
                  <span className="font-semibold">{String(t.account_id)}</span> · ${(Number(t.amount_cents) / 100).toFixed(2)}
                  <div className="font-mono text-[10px] text-slate-400">Checksum: {String(t.checksum).slice(0, 18)}...</div>
                </div>
                <StatusBadge status={t.reconciled ? 'verified' : 'failed'} />
              </div>
            ))}
          </div>
        </Panel>
      </div>
    </div>
  );
}
