import React from 'react';

export function StatusBadge({ status }: { status: string }) {
  const s = status.toLowerCase();
  const cls =
    s === 'healthy' || s === 'resolved' || s === 'verified' || s === 'verified_live' || s === 'connected' || s === 'ready'
      ? 'bg-emerald-500/15 text-emerald-600 dark:text-emerald-300 border-emerald-500/30'
      : s === 'degraded' || s === 'acknowledged' || s === 'investigating' || s === 'attention' || s === 'verified_simulated'
      ? 'bg-amber-500/15 text-amber-600 dark:text-amber-300 border-amber-500/30'
      : s === 'down' || s === 'critical' || s === 'open' || s === 'failed' || s === 'verification_failed' || s === 'aborted_stale_fencing_token'
      ? 'bg-rose-500/15 text-rose-600 dark:text-rose-300 border-rose-500/30'
      : 'bg-sky-500/15 text-sky-600 dark:text-sky-300 border-sky-500/30';

  const label = s === 'verified_simulated' ? 'verified_simulated (local)' : status;

  return (
    <span className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-semibold border uppercase tracking-wide ${cls}`}>
      {label}
    </span>
  );
}

export function ProvenanceBadge({ isSimulated }: { isSimulated: boolean }) {
  return isSimulated ? (
    <span className="inline-flex items-center px-2 py-0.5 rounded text-[10px] font-semibold bg-amber-500/15 text-amber-600 dark:text-amber-300 border border-amber-500/30">
      SIMULATED
    </span>
  ) : (
    <span className="inline-flex items-center px-2 py-0.5 rounded text-[10px] font-semibold bg-emerald-500/15 text-emerald-600 dark:text-emerald-300 border border-emerald-500/30">
      LIVE PROBE
    </span>
  );
}

export function Panel({ title, subtitle, action, children }: { title: string; subtitle?: string; action?: React.ReactNode; children: React.ReactNode }) {
  return (
    <section className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0f1b2e] p-5 shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
        <div>
          <h2 className="text-base font-semibold text-slate-900 dark:text-slate-100">{title}</h2>
          {subtitle && <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">{subtitle}</p>}
        </div>
        {action}
      </div>
      {children}
    </section>
  );
}
