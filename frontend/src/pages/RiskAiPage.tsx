import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { apiFetch } from '../api/client';
import { Panel, StatusBadge } from '../components/Badges';

export function RiskAiPage() {
  const queryClient = useQueryClient();
  const [contamination, setContamination] = useState(0.12);
  const [zThresh, setZThresh] = useState(2.5);

  const riskQ = useQuery({
    queryKey: ['risk'],
    queryFn: () => apiFetch<{ organization_risk_score: number; risk_classification: string; readiness_score: number; formula: string; limitations: string[]; service_assessments: Array<{ slug: string; name: string; risk_score: number; classification: string; factors: Record<string, number>; mitigations: string[] }> }>('/risk'),
  });
  const aiQ = useQuery({
    queryKey: ['intelligence'],
    queryFn: () => apiFetch<{ anomalies: Array<Record<string, unknown>>; root_cause_candidates: Array<Record<string, unknown>>; recommendations: Array<Record<string, unknown>>; limitations: string[] }>('/intelligence/insights'),
  });
  const calQ = useQuery({
    queryKey: ['calibration'],
    queryFn: () => apiFetch<{ isolation_contamination: number; z_score_threshold: number; last_benchmark_f1: number | null; last_benchmark: Record<string, unknown> }>('/intelligence/calibration'),
  });

  const snapMut = useMutation({
    mutationFn: () => apiFetch('/risk/snapshot', { method: 'POST' }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['risk'] }),
  });

  const calMut = useMutation({
    mutationFn: () =>
      apiFetch('/intelligence/calibration', {
        method: 'PUT',
        body: JSON.stringify({ isolation_contamination: contamination, z_score_threshold: zThresh }),
      }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['calibration'] }),
  });

  const benchMut = useMutation({
    mutationFn: () => apiFetch<Record<string, unknown>>('/intelligence/benchmark', { method: 'POST' }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['calibration'] }),
  });

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <Panel
          title="Explainable Risk Engine"
          subtitle={`Org Risk: ${riskQ.data?.organization_risk_score ?? '—'}/100 (${riskQ.data?.risk_classification ?? ''}) · Readiness: ${riskQ.data?.readiness_score ?? '—'}%`}
          action={
            <button onClick={() => snapMut.mutate()} className="px-3 py-1.5 rounded-lg bg-blue-600 text-white text-xs font-medium">
              Capture Snapshot
            </button>
          }
        >
          <div className="text-[11px] font-mono bg-slate-100 dark:bg-slate-900 p-3 rounded-xl mb-4 break-all">
            Formula: {riskQ.data?.formula}
          </div>
          <div className="space-y-3">
            {(riskQ.data?.service_assessments || []).map((a) => (
              <div key={a.slug} className="p-3 rounded-xl border border-slate-200 dark:border-slate-800">
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-sm">{a.name} ({a.slug})</span>
                  <div className="flex items-center gap-2">
                    <span className="text-xs font-mono font-bold">{a.risk_score}/100</span>
                    <StatusBadge status={a.classification} />
                  </div>
                </div>
                {a.mitigations.length > 0 && (
                  <ul className="mt-2 list-disc list-inside text-xs text-amber-600 dark:text-amber-300 space-y-0.5">
                    {a.mitigations.map((m) => (
                      <li key={m}>{m}</li>
                    ))}
                  </ul>
                )}
              </div>
            ))}
          </div>
        </Panel>

        <Panel title="AI Predictive Intelligence (Advisory Only)" subtitle="IsolationForest + Statistical Z-score anomaly detection & root-cause ranking">
          <div className="space-y-4">
            <div>
              <h3 className="text-xs font-bold uppercase text-slate-400 mb-2">Detected Anomalies</h3>
              {(aiQ.data?.anomalies || []).length === 0 ? (
                <p className="text-xs text-slate-500">No statistical anomalies detected in current telemetry window.</p>
              ) : (
                (aiQ.data?.anomalies || []).map((a) => (
                  <div key={String(a.slug)} className="p-3 rounded-xl border border-rose-500/30 bg-rose-500/10 text-xs mb-2">
                    <div className="font-semibold">{String(a.name)} · {String(a.method)} (confidence {Number(a.confidence) * 100}%)</div>
                    <div className="mt-1">{String(a.evidence)}</div>
                  </div>
                ))
              )}
            </div>

            <div>
              <h3 className="text-xs font-bold uppercase text-slate-400 mb-2">Root-Cause Candidates</h3>
              {(aiQ.data?.root_cause_candidates || []).length === 0 ? (
                <p className="text-xs text-slate-500">No open incidents requiring root-cause correlation.</p>
              ) : (
                (aiQ.data?.root_cause_candidates || []).map((r) => (
                  <div key={String(r.incident_id)} className="p-3 rounded-xl border border-slate-200 dark:border-slate-800 text-xs mb-2">
                    <div className="font-semibold">Suspected: {String(r.suspected_root_cause)} (confidence {Number(r.confidence) * 100}%)</div>
                    <div className="text-slate-500 mt-0.5">{String(r.evidence)}</div>
                  </div>
                ))
              )}
            </div>

            <div className="rounded-xl bg-slate-100 dark:bg-slate-900 p-3 text-[11px] text-slate-500 space-y-1">
              <div className="font-semibold text-slate-700 dark:text-slate-300">Model Limitations</div>
              {(aiQ.data?.limitations || []).map((l) => (
                <div key={l}>• {l}</div>
              ))}
            </div>
          </div>
        </Panel>
      </div>

      <Panel
        title="AI Anomaly Calibration & Reproducible Benchmark"
        subtitle="Measure actual Precision, Recall, F1-score & False Positive Rate on labeled fault telemetry"
        action={
          <button onClick={() => benchMut.mutate()} className="px-3.5 py-1.5 rounded-lg bg-emerald-600 text-white text-xs font-semibold">
            Run Anomaly Benchmark
          </button>
        }
      >
        <div className="grid grid-cols-1 md:grid-cols-2 gap-6 text-xs">
          <div className="space-y-3">
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block font-medium mb-1">IsolationForest Contamination</label>
                <input
                  type="number"
                  step="0.01"
                  min="0.01"
                  max="0.45"
                  value={contamination}
                  onChange={(e) => setContamination(Number(e.target.value))}
                  className="w-full rounded-xl border border-slate-300 dark:border-slate-700 bg-transparent px-3 py-2"
                />
              </div>
              <div>
                <label className="block font-medium mb-1">Z-Score Threshold</label>
                <input
                  type="number"
                  step="0.1"
                  min="1.0"
                  max="6.0"
                  value={zThresh}
                  onChange={(e) => setZThresh(Number(e.target.value))}
                  className="w-full rounded-xl border border-slate-300 dark:border-slate-700 bg-transparent px-3 py-2"
                />
              </div>
            </div>
            <button onClick={() => calMut.mutate()} className="px-4 py-2 rounded-xl bg-blue-600 text-white font-semibold">
              Save Calibration Parameters
            </button>
          </div>

          <div className="rounded-xl border border-slate-200 dark:border-slate-800 p-4">
            {calQ.data?.last_benchmark && 'f1_score' in calQ.data.last_benchmark ? (
              <div className="grid grid-cols-2 gap-2">
                <div>Precision: <b>{String(calQ.data.last_benchmark.precision)}</b></div>
                <div>Recall: <b>{String(calQ.data.last_benchmark.recall)}</b></div>
                <div>F1-Score: <b className="text-emerald-500">{String(calQ.data.last_benchmark.f1_score)}</b></div>
                <div>False Positive Rate: <b>{String(calQ.data.last_benchmark.false_positive_rate)}</b></div>
              </div>
            ) : (
              <p className="text-slate-500">Click &quot;Run Anomaly Benchmark&quot; to measure real Precision/Recall/F1 on the 50-sample fault suite.</p>
            )}
          </div>
        </div>
      </Panel>
    </div>
  );
}
