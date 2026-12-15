"""Failure simulation, controlled chaos experiments, and demo baseline reset routes."""

import json

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from backend.app.api.deps import Principal, require_permission
from backend.app.api.v1.helpers import resolve_service, serialize_service
from backend.app.api.v1.schemas import ChaosExperimentRequest, FailureSimulationRequest
from backend.app.db.base import get_db, utc_now
from backend.app.db.models import (
    BackupRecord,
    ChaosExperiment,
    Incident,
    MetricSample,
    MonitorCheck,
    RecoveryRun,
    Service,
    ServiceDependency,
)
from backend.app.services.audit import write_audit
from backend.app.services.chaos import run_chaos_experiment, terminate_chaos_experiment
from backend.app.services.dependency import calculate_blast_radius
from backend.app.services.incidents import create_incident
from backend.app.services.seed import seed_organization_baseline

router = APIRouter()


@router.post("/simulations/failure", tags=["Chaos & Simulation"])
def simulate_failure(
    req: FailureSimulationRequest,
    principal: Principal = Depends(require_permission("chaos:run")),
    db: Session = Depends(get_db),
):
    org_id = principal.organization_id
    svc = resolve_service(db, org_id, req.service_id)
    if not svc:
        raise HTTPException(status_code=404, detail="Service not found")
    if svc.status == "standby":
        raise HTTPException(status_code=400, detail="Cannot inject failure into standby environment")

    now = utc_now()
    if req.failure_type == "unavailable":
        svc.status = "down"
        svc.latency_ms = None
        svc.error_rate_pct = 100.0
        svc.availability_pct = 0.0
    elif req.failure_type == "latency":
        svc.status = "degraded"
        svc.latency_ms = 4200.0
        svc.error_rate_pct = 3.5
        svc.availability_pct = 96.5
    else:
        svc.status = "degraded"
        svc.latency_ms = 2500.0
        svc.error_rate_pct = 18.0
        svc.availability_pct = 88.0
    svc.updated_at = now

    db.add(
        MetricSample(
            organization_id=org_id,
            service_id=svc.id,
            status=svc.status,
            latency_ms=svc.latency_ms,
            error_rate_pct=svc.error_rate_pct,
            source=f"simulation:{req.failure_type}",
            observed_at=now,
        )
    )

    blast = calculate_blast_radius(db, org_id, svc.id) or {"affected_services": [], "critical_services_impacted": 0}
    sev = "SEV-1" if blast["critical_services_impacted"] > 0 else "SEV-2"
    inc = create_incident(
        db,
        org_id=org_id,
        service_id=svc.id,
        title=f"{svc.name} {svc.status} ({req.failure_type})",
        severity=sev,
        actor=principal.email,
        summary={"failure_type": req.failure_type, "simulated": True},
    )
    write_audit(
        db,
        organization_id=org_id,
        actor=principal.email,
        action="simulation.failure_injected",
        resource_type="service",
        resource_id=svc.id,
        details={"service": svc.slug, "failure_type": req.failure_type, "blast_radius": len(blast["affected_services"])},
    )
    return {
        "incident_id": inc.id,
        "failed_service": serialize_service(db, svc),
        "blast_radius": blast["affected_services"],
        "message": "Local simulation only; no external infrastructure was modified.",
    }


@router.get("/chaos/experiments", tags=["Chaos & Simulation"])
def list_chaos_experiments(
    principal: Principal = Depends(require_permission("services:read")),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(ChaosExperiment)
        .filter(ChaosExperiment.organization_id == principal.organization_id)
        .order_by(ChaosExperiment.created_at.desc())
        .limit(100)
        .all()
    )
    return [
        {
            "id": e.id,
            "service_id": e.service_id,
            "scenario": e.scenario,
            "status": e.status,
            "environment": e.environment,
            "approved_by": e.approved_by,
            "duration_seconds": e.duration_seconds,
            "report": json.loads(e.report_json),
            "created_at": e.created_at.isoformat(),
            "completed_at": e.completed_at.isoformat() if e.completed_at else None,
        }
        for e in rows
    ]


@router.post("/chaos/experiments", status_code=201, tags=["Chaos & Simulation"])
def launch_chaos_experiment(
    req: ChaosExperimentRequest,
    principal: Principal = Depends(require_permission("chaos:run")),
    db: Session = Depends(get_db),
):
    return run_chaos_experiment(
        db,
        org_id=principal.organization_id,
        service_identifier=req.service_id,
        scenario=req.scenario,
        actor=principal.email,
        approval=req.approval,
        duration_seconds=req.duration_seconds,
    )


@router.post("/chaos/experiments/{experiment_id}/terminate", tags=["Chaos & Simulation"])
def stop_chaos_experiment(
    experiment_id: str,
    principal: Principal = Depends(require_permission("chaos:run")),
    db: Session = Depends(get_db),
):
    return terminate_chaos_experiment(
        db,
        org_id=principal.organization_id,
        experiment_id=experiment_id,
        actor=principal.email,
    )


@router.post("/reset", tags=["Chaos & Simulation"])
def reset_environment(
    principal: Principal = Depends(require_permission("services:write")),
    db: Session = Depends(get_db),
):
    org_id = principal.organization_id
    db.query(ServiceDependency).filter(ServiceDependency.organization_id == org_id).delete()
    db.query(MetricSample).filter(MetricSample.organization_id == org_id).delete()
    db.query(RecoveryRun).filter(RecoveryRun.organization_id == org_id).delete()
    db.query(ChaosExperiment).filter(ChaosExperiment.organization_id == org_id).delete()
    db.query(Incident).filter(Incident.organization_id == org_id).delete()
    db.query(MonitorCheck).filter(MonitorCheck.organization_id == org_id).delete()
    db.query(BackupRecord).filter(BackupRecord.organization_id == org_id).delete()
    db.query(Service).filter(Service.organization_id == org_id).delete()
    db.flush()

    seed_organization_baseline(db, org_id, include_demo_services=True)
    write_audit(
        db,
        organization_id=org_id,
        actor=principal.email,
        action="environment.reset",
        resource_type="organization",
        resource_id=org_id,
        details={"status": "baseline_restored"},
    )
    return {"status": "reset"}
