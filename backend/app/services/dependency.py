"""NetworkX-powered dependency intelligence, SPOF detection, and blast-radius analysis."""

import networkx as nx
from sqlalchemy.orm import Session

from backend.app.db.models import Service, ServiceDependency


def build_org_graph(db: Session, org_id: str) -> tuple[nx.DiGraph, dict[str, Service]]:
    """Construct a directed graph where edge (A -> B) means B depends on A (failure of A impacts B)."""
    services = db.query(Service).filter(Service.organization_id == org_id).order_by(Service.slug).all()
    svc_map = {s.id: s for s in services}
    deps = db.query(ServiceDependency).filter(ServiceDependency.organization_id == org_id).all()

    graph = nx.DiGraph()
    for svc in services:
        graph.add_node(svc.id, slug=svc.slug, name=svc.name, status=svc.status, criticality=svc.criticality)

    for dep in deps:
        # source_service_id depends on target_service_id -> target failure cascades to source
        if dep.target_service_id in svc_map and dep.source_service_id in svc_map:
            graph.add_edge(dep.target_service_id, dep.source_service_id, dependency_type=dep.dependency_type)

    return graph, svc_map


def analyze_topology(db: Session, org_id: str) -> dict:
    """Compute dependency graph topology, cycles, depths, SPOFs, and shared dependencies."""
    graph, svc_map = build_org_graph(db, org_id)

    cycles = [[svc_map[n].slug for n in cycle] for cycle in nx.simple_cycles(graph)]
    is_dag = len(cycles) == 0

    layers: dict[str, int] = {}
    if is_dag and len(graph.nodes) > 0:
        for depth, gen in enumerate(nx.topological_generations(graph)):
            for node_id in gen:
                layers[node_id] = depth
    else:
        for node_id in graph.nodes:
            layers[node_id] = 0

    spofs: list[dict] = []
    shared_dependencies: list[dict] = []
    nodes_out: list[dict] = []

    for node_id, svc in svc_map.items():
        downstream_impacted = sorted(nx.descendants(graph, node_id))
        upstream_deps = sorted(graph.predecessors(node_id))
        dependents = sorted(graph.successors(node_id))

        is_shared = len(dependents) >= 2
        # Single point of failure: impacts >= 2 services OR is critical with >= 1 active dependent
        active_impacted = [d for d in downstream_impacted if svc_map[d].status != "standby"]
        is_spof = len(active_impacted) >= 2 or (svc.criticality == "critical" and len(active_impacted) >= 1)

        if is_shared:
            shared_dependencies.append(
                {
                    "service_id": svc.id,
                    "slug": svc.slug,
                    "name": svc.name,
                    "direct_dependents": [svc_map[d].slug for d in dependents],
                    "total_blast_radius": len(downstream_impacted),
                }
            )
        if is_spof and svc.status != "standby":
            spofs.append(
                {
                    "service_id": svc.id,
                    "slug": svc.slug,
                    "name": svc.name,
                    "criticality": svc.criticality,
                    "impacted_count": len(active_impacted),
                    "impacted_slugs": [svc_map[d].slug for d in active_impacted],
                }
            )

        nodes_out.append(
            {
                "id": svc.id,
                "slug": svc.slug,
                "name": svc.name,
                "status": svc.status,
                "criticality": svc.criticality,
                "provider": svc.provider,
                "is_simulated": svc.is_simulated,
                "layer": layers.get(node_id, 0),
                "depends_on": [svc_map[u].slug for u in upstream_deps],
                "direct_dependents": [svc_map[d].slug for d in dependents],
                "blast_radius_count": len(downstream_impacted),
                "is_spof": is_spof and svc.status != "standby",
                "is_shared": is_shared,
            }
        )

    edges_out = [
        {
            "id": f"{u}->{v}",
            "from_id": u,
            "to_id": v,
            "from": svc_map[u].slug,
            "to": svc_map[v].slug,
            "dependency_type": data.get("dependency_type", "runtime"),
        }
        for u, v, data in graph.edges(data=True)
    ]

    return {
        "is_dag": is_dag,
        "cycles": cycles,
        "max_depth": max(layers.values(), default=0),
        "nodes": nodes_out,
        "edges": edges_out,
        "single_points_of_failure": spofs,
        "shared_dependencies": shared_dependencies,
    }


def calculate_blast_radius(db: Session, org_id: str, service_identifier: str) -> dict | None:
    """Calculate cascading blast radius if service_identifier (id or slug) fails."""
    graph, svc_map = build_org_graph(db, org_id)
    target = svc_map.get(service_identifier) or next(
        (s for s in svc_map.values() if s.slug == service_identifier), None
    )
    if not target:
        return None

    descendants = nx.descendants(graph, target.id)
    affected_ids = [target.id] + sorted(descendants)
    affected = []
    for sid in affected_ids:
        svc = svc_map[sid]
        depth = 0 if sid == target.id else nx.shortest_path_length(graph, target.id, sid)
        affected.append(
            {
                "id": svc.id,
                "slug": svc.slug,
                "name": svc.name,
                "status": svc.status,
                "criticality": svc.criticality,
                "cascade_depth": depth,
            }
        )

    critical_count = sum(1 for a in affected if a["criticality"] == "critical")
    return {
        "target_service": {"id": target.id, "slug": target.slug, "name": target.name, "criticality": target.criticality},
        "affected_services": affected,
        "total_impacted": len(affected),
        "critical_services_impacted": critical_count,
    }


def would_create_cycle(db: Session, org_id: str, source_id: str, target_ids: list[str]) -> bool:
    """Return True if adding dependencies (source depends on targets) introduces a cycle."""
    graph, _ = build_org_graph(db, org_id)
    for tgt_id in target_ids:
        if tgt_id == source_id:
            return True
        graph.add_edge(tgt_id, source_id)
    return not nx.is_directed_acyclic_graph(graph)
