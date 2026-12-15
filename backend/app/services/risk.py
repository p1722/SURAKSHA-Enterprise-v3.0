"""Explainable Risk Assessment Engine with documented weighted formulas and limitations."""

import json

from sqlalchemy.orm import Session

from backend.app.db.models import BackupRecord, Incident, RiskSnapshot, Service
from backend.app.services.dependency import analyze_topology

CRITICALITY_WEIGHT = {
    "critical": 1.35,
    "high": 1.15,
    "medium": 1.0,
    "low": 0.8,
}

RISK_LIMITATIONS = [
    "Risk scores are deterministic engineering heuristics, not actuarial or compliance certifications.",
    "Simulated services reflect local demonstration state unless connected to live monitoring probes.",
    "Geographic concentration uses provider/region metadata as declared in inventory.",
]


def _classify_risk(score: float) -> str:
    if score >= 70:
        return "critical"
    if score >= 45:
        return "high"
    if score >= 20:
        return "medium"
    return "low"


def evaluate_organization_risk(db: Session, org_id: str, persist_snapshot: bool = False) -> dict:
    """Compute explainable service-level and organization-level risk and unified readiness score."""
    services = db.query(Service).filter(Service.organization_id == org_id).order_by(Service.slug).all()
    topology = analyze_topology(db, org_id)
    topo_by_id = {n["id"]: n for n in topology["nodes"]}

    open_incidents = (
        db.query(Incident)
        .filter(Incident.organization_id == org_id, Incident.status.in_(["open", "acknowledged", "investigating"]))
        .count()
    )
    verified_backups = {
        b.service_id
        for b in db.query(BackupRecord)
        .filter(BackupRecord.organization_id == org_id, BackupRecord.verified.is_(True))
        .all()
    }

    active_services = [s for s in services if s.status != "standby"]
    region_counts: dict[str, int] = {}
    for svc in active_services:
        region_counts[svc.region] = region_counts.get(svc.region, 0) + 1
    max_region_share = max(region_counts.values(), default=0) / max(1, len(active_services))
    concentration_penalty = 6.0 if len(active_services) >= 3 and max_region_share > 0.6 else 0.0

    service_assessments = []
    for svc in services:
        node_info = topo_by_id.get(svc.id, {})
        blast_count = node_info.get("blast_radius_count", 0)
        is_spof = node_info.get("is_spof", False)

        availability_penalty = 35.0 if svc.status == "down" else (18.0 if svc.status == "degraded" else max(0.0, (100.0 - svc.availability_pct) * 1.5))
        latency_penalty = min(15.0, max(0.0, ((svc.latency_ms or 0.0) - 250.0) / 150.0)) if svc.latency_ms else (10.0 if svc.status == "down" else 0.0)
        error_penalty = min(15.0, svc.error_rate_pct * 0.5)
        blast_penalty = min(16.0, blast_count * 4.0) + (8.0 if is_spof else 0.0)
        replication_penalty = 8.0 if svc.replication_lag_sec > 30.0 else 0.0
        backup_penalty = 8.0 if (svc.kind == "database" and svc.id not in verified_backups) or svc.backup_age_hours > 24.0 else 0.0

        raw_score = (
            availability_penalty
            + latency_penalty
            + error_penalty
            + blast_penalty
            + replication_penalty
            + backup_penalty
            + (concentration_penalty if svc.status != "standby" else 0.0)
        )
        weight = CRITICALITY_WEIGHT.get(svc.criticality, 1.0)
        final_score = round(min(100.0, raw_score * weight), 1)

        factors = {
            "availability_penalty": round(availability_penalty, 1),
            "latency_penalty": round(latency_penalty, 1),
            "error_penalty": round(error_penalty, 1),
            "dependency_blast_penalty": round(blast_penalty, 1),
            "replication_lag_penalty": round(replication_penalty, 1),
            "backup_health_penalty": round(backup_penalty, 1),
            "geographic_concentration_penalty": round(concentration_penalty if svc.status != "standby" else 0.0, 1),
            "criticality_multiplier": weight,
        }

        mitigations = []
        if svc.status in ("down", "degraded"):
            mitigations.append(f"Initiate approval-gated recovery assessment for {svc.name}.")
        if is_spof:
            mitigations.append(f"Eliminate single point of failure on {svc.slug} by introducing multi-zone redundancy.")
        if svc.kind == "database" and svc.id not in verified_backups:
            mitigations.append(f"Run and verify a fresh backup snapshot for database {svc.slug}.")
        if svc.replication_lag_sec > 30.0:
            mitigations.append("Investigate replication lag before permitting automated or manual failover.")
        if concentration_penalty > 0 and svc.status != "standby":
            mitigations.append("Distribute active workloads across multiple independent regions or availability zones.")

        service_assessments.append(
            {
                "service_id": svc.id,
                "slug": svc.slug,
                "name": svc.name,
                "status": svc.status,
                "criticality": svc.criticality,
                "risk_score": final_score,
                "classification": _classify_risk(final_score),
                "factors": factors,
                "mitigations": mitigations,
            }
        )

    # Unified organization readiness score (used consistently across /overview, /readiness, /risk)
    down_count = sum(1 for s in active_services if s.status == "down")
    degraded_count = sum(1 for s in active_services if s.status == "degraded")
    has_standby = any(s.status == "standby" or s.kind == "recovery" for s in services)

    issues = []
    for s in active_services:
        if s.status == "down":
            issues.append(f"{s.name} unavailable")
        elif s.status == "degraded":
            issues.append(f"{s.name} degraded")
    if not has_standby:
        issues.append("No healthy standby recovery capacity registered")
    if open_incidents > 0:
        issues.append(f"{open_incidents} open incident(s) requiring attention")

    readiness_score = max(
        0,
        100 - (down_count * 20) - (degraded_count * 10) - (0 if has_standby else 15) - min(20, open_incidents * 4),
    )
    avg_service_risk = round(
        sum(a["risk_score"] for a in service_assessments) / max(1, len(service_assessments)),
        1,
    )
    org_risk_score = round(min(100.0, max(avg_service_risk, 100.0 - readiness_score)), 1)

    if persist_snapshot:
        all_mitigations = list({m for a in service_assessments for m in a["mitigations"]})
        db.add(
            RiskSnapshot(
                organization_id=org_id,
                service_id=None,
                score=org_risk_score,
                classification=_classify_risk(org_risk_score),
                readiness_score=float(readiness_score),
                factors_json=json.dumps(
                    {
                        "down_services": down_count,
                        "degraded_services": degraded_count,
                        "open_incidents": open_incidents,
                        "has_standby": has_standby,
                        "spof_count": len(topology["single_points_of_failure"]),
                    }
                ),
                mitigations_json=json.dumps(all_mitigations),
            )
        )
        db.flush()

    return {
        "organization_risk_score": org_risk_score,
        "risk_classification": _classify_risk(org_risk_score),
        "readiness_score": readiness_score,
        "readiness_rating": "strong" if readiness_score >= 80 else "attention" if readiness_score >= 50 else "critical",
        "issues": issues,
        "spof_count": len(topology["single_points_of_failure"]),
        "service_assessments": service_assessments,
        "formula": "min(100, (availability_penalty + latency_penalty + error_penalty + dependency_blast_penalty + replication_lag_penalty + backup_penalty + geo_concentration_penalty) * criticality_multiplier)",
        "limitations": RISK_LIMITATIONS,
    }
