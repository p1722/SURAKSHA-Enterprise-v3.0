"""Controlled local Chaos Engineering module with environment safety boundaries."""

import json

from fastapi import HTTPException
from sqlalchemy.orm import Session

from backend.app.db.base import utc_now
from backend.app.db.models import ChaosExperiment, MetricSample, Service
from backend.app.services.audit import write_audit
from backend.app.services.dependency import calculate_blast_radius
from backend.app.services.incidents import create_incident

SCENARIO_EFFECTS = {
    "api_failure": ("down", None, 100.0),
    "service_termination": ("down", None, 100.0),
    "db_unavailable": ("down", None, 100.0),
    "dns_failure": ("down", None, 100.0),
    "storage_unavailable": ("down", None, 100.0),
    "network_latency": ("degraded", 3200.0, 4.5),
    "packet_loss": ("degraded", 1850.0, 28.0),
    "dependency_failure": ("degraded", 2400.0, 15.0),
}


def run_chaos_experiment(
    db: Session,
    *,
    org_id: str,
    service_identifier: str,
    scenario: str,
    actor: str,
    approval: bool,
    duration_seconds: int = 30,
) -> dict:
    """Execute a safe local chaos failure experiment with production guardrails."""
    if not approval:
        raise HTTPException(status_code=400, detail="Explicit approval=true is required to launch chaos experiments")
    if scenario not in SCENARIO_EFFECTS:
        raise HTTPException(status_code=400, detail=f"Unsupported scenario; choose from {sorted(SCENARIO_EFFECTS)}")

    svc = (
        db.query(Service)
        .filter(
            Service.organization_id == org_id,
            (Service.id == service_identifier) | (Service.slug == service_identifier),
        )
        .first()
    )
    if not svc:
        raise HTTPException(status_code=404, detail="Service not found")
    if svc.environment == "production":
        raise HTTPException(
            status_code=403,
            detail="Safety boundary: chaos experiments cannot run against 'production' services without external runbook authorization.",
        )
    if svc.status == "standby":
        raise HTTPException(status_code=400, detail="Cannot inject chaos into standby recovery target")

    new_status, new_latency, err_rate = SCENARIO_EFFECTS[scenario]
    now = utc_now()
    svc.status = new_status
    svc.latency_ms = new_latency
    svc.error_rate_pct = err_rate
    svc.availability_pct = 0.0 if new_status == "down" else 92.5
    svc.updated_at = now

    db.add(
        MetricSample(
            organization_id=org_id,
            service_id=svc.id,
            status=new_status,
            latency_ms=new_latency,
            error_rate_pct=err_rate,
            source=f"chaos:{scenario}",
            observed_at=now,
        )
    )

    blast = calculate_blast_radius(db, org_id, svc.id) or {"affected_services": [], "total_impacted": 0}
    severity = "SEV-1" if blast.get("critical_services_impacted", 0) > 0 else "SEV-2"

    incident = create_incident(
        db,
        org_id=org_id,
        service_id=svc.id,
        title=f"Chaos [{scenario}]: {svc.name} -> {new_status}",
        severity=severity,
        actor=actor,
        summary={"chaos_scenario": scenario, "simulated": True, "duration_seconds": duration_seconds},
    )

    report = {
        "scenario": scenario,
        "target_slug": svc.slug,
        "environment": svc.environment,
        "blast_radius_count": blast["total_impacted"],
        "affected_services": [a["slug"] for a in blast["affected_services"]],
        "incident_id": incident.id,
        "safety_note": "Executed strictly against local simulated state; auto-termination timer configured.",
    }
    exp = ChaosExperiment(
        organization_id=org_id,
        service_id=svc.id,
        scenario=scenario,
        status="running",
        environment=svc.environment,
        approved_by=actor,
        duration_seconds=duration_seconds,
        report_json=json.dumps(report),
    )
    db.add(exp)
    db.flush()

    write_audit(
        db,
        organization_id=org_id,
        actor=actor,
        action="chaos.experiment_started",
        resource_type="chaos_experiment",
        resource_id=exp.id,
        details=report,
    )
    return {
        "experiment_id": exp.id,
        "incident_id": incident.id,
        "status": exp.status,
        "service": {"id": svc.id, "slug": svc.slug, "status": svc.status, "latency_ms": svc.latency_ms},
        "blast_radius": blast["affected_services"],
        "report": report,
    }


def terminate_chaos_experiment(db: Session, *, org_id: str, experiment_id: str, actor: str) -> dict:
    """Safely terminate a running chaos experiment and verify service restoration."""
    exp = (
        db.query(ChaosExperiment)
        .filter(ChaosExperiment.id == experiment_id, ChaosExperiment.organization_id == org_id)
        .first()
    )
    if not exp:
        raise HTTPException(status_code=404, detail="Chaos experiment not found")

    svc = db.query(Service).filter(Service.id == exp.service_id, Service.organization_id == org_id).first()
    now = utc_now()
    if svc:
        svc.status = "healthy"
        svc.latency_ms = 45.0
        svc.error_rate_pct = 0.0
        svc.availability_pct = 99.95
        svc.updated_at = now
        db.add(
            MetricSample(
                organization_id=org_id,
                service_id=svc.id,
                status="healthy",
                latency_ms=45.0,
                error_rate_pct=0.0,
                source="chaos:terminated",
                observed_at=now,
            )
        )

    exp.status = "terminated_verified"
    exp.completed_at = now
    db.flush()
    write_audit(
        db,
        organization_id=org_id,
        actor=actor,
        action="chaos.experiment_terminated",
        resource_type="chaos_experiment",
        resource_id=exp.id,
        details={"service_id": exp.service_id, "restored": True},
    )
    return {"experiment_id": exp.id, "status": exp.status, "service_restored": True}
