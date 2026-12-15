import React, { useMemo, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Background, Controls, Edge, Node, ReactFlow } from '@xyflow/react';
import '@xyflow/react/dist/style.css';
import { apiFetch } from '../api/client';
import { Panel, StatusBadge } from '../components/Badges';

interface TopoData {
  is_dag: boolean;
  max_depth: number;
  nodes: Array<{
    id: string;
    slug: string;
    name: string;
    status: string;
    criticality: string;
    layer: number;
    is_spof: boolean;
    blast_radius_count: number;
  }>;
  edges: Array<{ id: string; from: string; to: string; from_id: string; to_id: string }>;
  single_points_of_failure: Array<{ slug: string; name: string; impacted_count: number; impacted_slugs: string[] }>;
}

export function TopologyPage() {
  const [selectedSlug, setSelectedSlug] = useState<string>('');

  const topoQ = useQuery({
    queryKey: ['dependencies'],
    queryFn: () => apiFetch<TopoData>('/dependencies'),
  });

  const blastQ = useQuery({
    queryKey: ['blast-radius', selectedSlug],
    queryFn: () => apiFetch<{ target_service: { name: string; slug: string }; total_impacted: number; critical_services_impacted: number; affected_services: Array<{ slug: string; name: string; criticality: string; cascade_depth: number }> }>(`/blast-radius/${selectedSlug}`),
    enabled: Boolean(selectedSlug),
  });

  const { flowNodes, flowEdges } = useMemo(() => {
    const topo = topoQ.data;
    if (!topo) return { flowNodes: [] as Node[], flowEdges: [] as Edge[] };

    const byLayer: Record<number, typeof topo.nodes> = {};
    for (const n of topo.nodes) {
      byLayer[n.layer] = byLayer[n.layer] || [];
      byLayer[n.layer].push(n);
    }

    const impactedSlugs = new Set((blastQ.data?.affected_services || []).map((a) => a.slug));

    const nodes: Node[] = [];
    for (const [layerStr, group] of Object.entries(byLayer)) {
      const layer = Number(layerStr);
      group.forEach((n, idx) => {
        const isImpacted = impactedSlugs.has(n.slug);
        const bg =
          n.status === 'down'
            ? '#4c1d2a'
            : n.status === 'degraded'
            ? '#473317'
            : n.status === 'standby'
            ? '#172e4c'
            : '#10352c';
        nodes.push({
          id: n.id,
          position: { x: layer * 260 + 40, y: idx * 115 + 30 },
          data: {
            label: `${n.name} (${n.slug})${n.is_spof ? ' [SPOF]' : ''}`,
          },
          style: {
            background: bg,
            color: '#f8fafc',
            border: isImpacted ? '2px solid #f59e0b' : '1px solid #334155',
            borderRadius: 12,
            padding: 10,
            fontSize: 12,
            width: 205,
          },
        });
      });
    }

    const edges: Edge[] = topo.edges.map((e) => ({
      id: e.id,
      source: e.from_id,
      target: e.to_id,
      animated: true,
      style: { stroke: '#60a5fa', strokeWidth: 2 },
    }));

    return { flowNodes: nodes, flowEdges: edges };
  }, [topoQ.data, blastQ.data]);

  return (
    <div className="space-y-6">
      <Panel
        title="Interactive Dependency Intelligence Graph"
        subtitle="Powered by NetworkX · Click any node to simulate cascading blast radius without modifying infrastructure"
      >
        <div className="h-[440px] rounded-xl border border-slate-200 dark:border-slate-800 overflow-hidden bg-slate-950">
          <ReactFlow
            nodes={flowNodes}
            edges={flowEdges}
            fitView
            onNodeClick={(_evt, node) => {
              const found = topoQ.data?.nodes.find((n) => n.id === node.id);
              if (found) setSelectedSlug(found.slug);
            }}
          >
            <Background />
            <Controls />
          </ReactFlow>
        </div>
      </Panel>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <Panel title="Single Points of Failure (SPOFs)" subtitle={`DAG Valid: ${topoQ.data?.is_dag ? 'Yes' : 'Cycle Detected'} · Max Depth: ${topoQ.data?.max_depth ?? 0}`}>
          <div className="space-y-2.5">
            {(topoQ.data?.single_points_of_failure || []).map((spof) => (
              <div
                key={spof.slug}
                onClick={() => setSelectedSlug(spof.slug)}
                className="p-3 rounded-xl border border-amber-500/30 bg-amber-500/10 cursor-pointer flex items-center justify-between"
              >
                <div>
                  <div className="text-xs font-bold">{spof.name} ({spof.slug})</div>
                  <div className="text-[11px] text-slate-500 dark:text-slate-300">Impacts: {spof.impacted_slugs.join(', ')}</div>
                </div>
                <span className="text-xs font-semibold text-amber-500">{spof.impacted_count} downstream</span>
              </div>
            ))}
          </div>
        </Panel>

        <Panel title="Blast-Radius Preview" subtitle={selectedSlug ? `Selected node: ${selectedSlug}` : 'Select a node in the graph or SPOF list'}>
          {blastQ.data ? (
            <div className="space-y-3">
              <div className="text-xs">
                Failure of <b>{blastQ.data.target_service.name}</b> impacts{' '}
                <b>{blastQ.data.total_impacted}</b> service(s) ({blastQ.data.critical_services_impacted} critical).
              </div>
              <div className="divide-y divide-slate-200 dark:divide-slate-800">
                {blastQ.data.affected_services.map((a) => (
                  <div key={a.slug} className="py-2 flex items-center justify-between text-xs">
                    <span>
                      {a.name} ({a.slug}) · depth {a.cascade_depth}
                    </span>
                    <StatusBadge status={a.criticality} />
                  </div>
                ))}
              </div>
            </div>
          ) : (
            <p className="text-xs text-slate-500">Click any node in the topology graph above to inspect cascading impact.</p>
          )}
        </Panel>
      </div>
    </div>
  );
}
