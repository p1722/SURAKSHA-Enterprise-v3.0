"""Core resilience routes: inventory, discovery, monitoring, dependencies, risk, incidents, recovery, chaos, AI, analytics."""

import asyncio
from datetime import timedelta
import json

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi.responses import StreamingResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from backend.app.api.deps import Principal, get_current_principal, require_permission
from backend.app.api.v1.schemas import (
    AlertIngestRequest,
    BackupCreateRequest,
    CalibrationUpdateRequest,
    ChaosExperimentRequest,
    ConnectEndpointRequest,
    DiscoveryRunRequest,
    FailureSimulationRequest,
    IncidentCreateRequest,
    IncidentUpdateRequest,
    LedgerTxRequest,
    MonitorCheckCreateRequest,
    MonitorSuppressRequest,
    NotificationChannelCreateRequest,
    PolicyUpdateRequest,
    RecoveryRequest,
    ServiceCreateRequest,
)
from backend.app.core.config import get_settings
from backend.app.core.events import event_bus
from backend.app.db.base import get_db, utc_now
from backend.app.db.models import (
    AuditLog,
    BackupRecord,
    ChaosExperiment,
    CloudIntegration,
    Incident,
    LedgerTransaction,
    MetricSample,
    MonitorCheck,
    NotificationChannel,
    NotificationDelivery,
    RecoveryPolicy,
    RecoveryRun,
    RiskSnapshot,
    Service,
    ServiceDependency,
)
from backend.app.services.ai_intelligence import analyze_anomalies_and_recommendations
from backend.app.services.calibration import (
    get_or_create_calibration,
    run_anomaly_benchmark,
    serialize_calibration,
    update_calibration,
)
from backend.app.services.analytics import compute_sre_analytics, export_incidents_csv, export_resilience_pdf
from backend.app.services.audit import write_audit
from backend.app.services.chaos import run_chaos_experiment, terminate_chaos_experiment
from backend.app.services.data_integrity import (
    create_backup_snapshot,
    reconcile_ledger,
    record_ledger_transaction,
    run_restore_drill,
)
from backend.app.services.dependency import analyze_topology, calculate_blast_radius, would_create_cycle
from backend.app.services.discovery import inspect_cloud_adapter, run_provider_discovery
from backend.app.services.incidents import create_incident, serialize_incident, update_incident
from backend.app.services.monitoring import (
    monitoring_scheduler,
    render_prometheus_metrics,
    run_due_monitor_checks,
    run_monitor_check,
)
from backend.app.services.recovery import execute_recovery_workflow
from backend.app.services.risk import evaluate_organization_risk
from backend.app.services.seed import seed_organization_baseline

router = APIRouter()


def _resolve_service(db: Session, org_id: str, identifier: str) -> Service | None:
    return (
        db.query(Service)
        .filter(Service.organization_id == org_id, (Service.id == identifier) | (Service.slug == identifier))
        .first()
    )


def _serialize_service(db: Session, svc: Service) -> dict:
    deps = db.query(ServiceDependency).filter(ServiceDependency.source_service_id == svc.id).all()
    target_ids = [d.target_service_id for d in deps]
    targets = db.query(Service).filter(Service.id.in_(target_ids)).all() if target_ids else []
    return {
        "id": svc.slug,
        "uuid": svc.id,
        "slug": svc.slug,
        "name": svc.name,
        "provider": svc.provider,
        "kind": svc.kind,
        "environment": svc.environment,
        "region": svc.region,
        "owner_team": svc.owner_team,
        "criticality": svc.criticality,
        "status": svc.status,
        "is_simulated": svc.is_simulated,
        "endpoint": svc.endpoint,
        "latency_ms": svc.latency_ms,
        "error_rate_pct": svc.error_rate_pct,
        "availability_pct": svc.availability_pct,
        "replication_lag_sec": svc.replication_lag_sec,
        "backup_age_hours": svc.backup_age_hours,
        "depends_on": [t.slug for t in targets],
        "updated_at": svc.updated_at.isoformat(),
    }


# ---------------------------------------------------------------------------
# Health, Liveness, Readiness, Prometheus Metrics
# ---------------------------------------------------------------------------
@router.get("/health", tags=["Platform Health"])
def health(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))
    return {
        "status": "healthy",
        "database": "connected",
        "version": get_settings().app_version,
        "timestamp": utc_now().isoformat(),
    }


@router.get("/health/live", tags=["Platform Health"])
def liveness():
    return {"status": "alive", "timestamp": utc_now().isoformat()}


@router.get("/health/ready", tags=["Platform Health"])
def readiness_probe(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))
    return {"status": "ready", "database": "ok", "timestamp": utc_now().isoformat()}


@router.get("/metrics", tags=["Observability"])
def prometheus_metrics(db: Session = Depends(get_db)):
    payload, media_type = render_prometheus_metrics(db)
    return Response(content=payload, media_type=media_type)


# ---------------------------------------------------------------------------
# Overview & Unified Readiness
# ---------------------------------------------------------------------------
@router.get("/overview", tags=["Overview"])
def overview(principal: Principal = Depends(require_permission("services:read")), db: Session = Depends(get_db)):
    services = db.query(Service).filter(Service.organization_id == principal.organization_id).all()
    active = [s for s in services if s.status != "standby"]
    open_count = (
        db.query(Incident)
        .filter(
            Incident.organization_id == principal.organization_id,
            Incident.status.in_(["open", "acknowledged", "investigating"]),
        )
        .count()
    )
    total_incidents = db.query(Incident).filter(Incident.organization_id == principal.organization_id).count()
    risk = evaluate_organization_risk(db, principal.organization_id, persist_snapshot=False)
    return {
        "services_total": len(services),
        "healthy": sum(1 for s in active if s.status == "healthy"),
        "degraded": sum(1 for s in active if s.status == "degraded"),
        "down": sum(1 for s in active if s.status == "down"),
        "standby": sum(1 for s in services if s.status == "standby"),
        "simulated_services": sum(1 for s in services if s.is_simulated),
        "live_services": sum(1 for s in services if not s.is_simulated),
        "open_incidents": open_count,
        "total_incidents": total_incidents,
        "readiness_score": risk["readiness_score"],
        "risk_score": risk["organization_risk_score"],
        "spof_count": risk["spof_count"],
        "timestamp": utc_now().isoformat(),
    }


@router.get("/readiness", tags=["Risk"])
def readiness(principal: Principal = Depends(require_permission("risk:read")), db: Session = Depends(get_db)):
    risk = evaluate_organization_risk(db, principal.organization_id, persist_snapshot=False)
    return {
        "score": risk["readiness_score"],
        "rating": risk["readiness_rating"],
        "issues": risk["issues"],
        "disclaimer": "Illustrative engineering indicator; not a compliance certification.",
    }


# ---------------------------------------------------------------------------
# Service Inventory
# ---------------------------------------------------------------------------
@router.get("/services", tags=["Inventory"])
def list_services(
    search: str | None = Query(default=None),
    status: str | None = Query(default=None),
    environment: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    principal: Principal = Depends(require_permission("services:read")),
    db: Session = Depends(get_db),
):
    q = db.query(Service).filter(Service.organization_id == principal.organization_id)
    if status:
        q = q.filter(Service.status == status)
    if environment:
        q = q.filter(Service.environment == environment)
    if search:
        like = f"%{search.strip()}%"
        q = q.filter((Service.name.ilike(like)) | (Service.slug.ilike(like)) | (Service.provider.ilike(like)))
    rows = q.order_by(Service.slug.asc()).offset(offset).limit(limit).all()
    return [_serialize_service(db, s) for s in rows]


@router.post("/services", tags=["Inventory"])
def create_service(
    req: ServiceCreateRequest,
    principal: Principal = Depends(require_permission("services:write")),
    db: Session = Depends(get_db),
):
    org_id = principal.organization_id
    if _resolve_service(db, org_id, req.id):
        raise HTTPException(status_code=409, detail="Service ID already exists in organization")

    dep_targets: list[Service] = []
    for dep_slug in req.depends_on:
        if dep_slug == req.id:
            raise HTTPException(status_code=400, detail="Self-dependency is not allowed")
        tgt = _resolve_service(db, org_id, dep_slug)
        if not tgt:
            raise HTTPException(status_code=400, detail=f"Unknown dependency '{dep_slug}'")
        dep_targets.append(tgt)

    svc = Service(
        organization_id=org_id,
        slug=req.id,
        name=req.name,
        provider=req.provider,
        kind=req.kind,
        environment=req.environment,
        region=req.region,
        owner_team=req.owner_team,
        criticality=req.criticality,
        status="standby" if req.kind == "recovery" else "healthy",
        is_simulated=req.is_simulated,
        endpoint=req.endpoint,
        latency_ms=15.0 if req.kind != "recovery" else 0.0,
    )
    db.add(svc)
    db.flush()

    if dep_targets and would_create_cycle(db, org_id, svc.id, [t.id for t in dep_targets]):
        raise HTTPException(status_code=400, detail="Dependency would introduce a circular cycle")

    for tgt in dep_targets:
        db.add(
            ServiceDependency(
                organization_id=org_id,
                source_service_id=svc.id,
                target_service_id=tgt.id,
            )
        )
    db.add(
        MetricSample(
            organization_id=org_id,
            service_id=svc.id,
            status=svc.status,
            latency_ms=svc.latency_ms,
            source="registration",
        )
    )
    write_audit(
        db,
        organization_id=org_id,
        actor=principal.email,
        action="service.registered",
        resource_type="service",
        resource_id=svc.id,
        details={"slug": svc.slug, "depends_on": req.depends_on},
    )
    return {"status": "registered", "service_id": svc.slug, "service": _serialize_service(db, svc)}


@router.delete("/services/{service_id}", tags=["Inventory"])
def delete_service(
    service_id: str,
    principal: Principal = Depends(require_permission("services:write")),
    db: Session = Depends(get_db),
):
    org_id = principal.organization_id
    svc = _resolve_service(db, org_id, service_id)
    if not svc:
        raise HTTPException(status_code=404, detail="Service not found")
    dependents = (
        db.query(ServiceDependency)
        .filter(ServiceDependency.organization_id == org_id, ServiceDependency.target_service_id == svc.id)
        .count()
    )
    if dependents > 0:
        raise HTTPException(status_code=409, detail="Cannot delete service while other services depend on it")
    slug = svc.slug
    db.delete(svc)
    write_audit(
        db,
        organization_id=org_id,
        actor=principal.email,
        action="service.deleted",
        resource_type="service",
        resource_id=slug,
        details={"slug": slug},
    )
    return {"status": "deleted", "service_id": slug}


# ---------------------------------------------------------------------------
# Discovery Engine
# ---------------------------------------------------------------------------
@router.get("/discovery/integrations", tags=["Discovery"])
def list_integrations(
    principal: Principal = Depends(require_permission("services:read")),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(CloudIntegration)
        .filter(CloudIntegration.organization_id == principal.organization_id)
        .order_by(CloudIntegration.provider.asc())
        .all()
    )
    adapters = {p: inspect_cloud_adapter(p) for p in ("aws", "azure", "gcp", "kubernetes")}
    return {
        "integrations": [
            {
                "id": r.id,
                "provider": r.provider,
                "name": r.name,
                "mode": r.mode,
                "status": r.status,
                "region": r.region,
                "last_sync_at": r.last_sync_at.isoformat() if r.last_sync_at else None,
                "last_error": r.last_error,
            }
            for r in rows
        ],
        "adapter_diagnostics": adapters,
    }


@router.post("/discovery/run", tags=["Discovery"])
def trigger_discovery(
    req: DiscoveryRunRequest,
    principal: Principal = Depends(require_permission("discovery:run")),
    db: Session = Depends(get_db),
):
    return run_provider_discovery(db, org_id=principal.organization_id, provider=req.provider, actor=principal.email)


# ---------------------------------------------------------------------------
# Dependency Intelligence (NetworkX)
# ---------------------------------------------------------------------------
@router.get("/dependencies", tags=["Dependencies"])
def get_dependencies(
    principal: Principal = Depends(require_permission("services:read")),
    db: Session = Depends(get_db),
):
    return analyze_topology(db, principal.organization_id)


@router.get("/blast-radius/{service_id}", tags=["Dependencies"])
def get_blast_radius(
    service_id: str,
    principal: Principal = Depends(require_permission("services:read")),
    db: Session = Depends(get_db),
):
    result = calculate_blast_radius(db, principal.organization_id, service_id)
    if not result:
        raise HTTPException(status_code=404, detail="Service not found")
    return result


# ---------------------------------------------------------------------------
# Monitoring & Metrics
# ---------------------------------------------------------------------------
@router.get("/monitoring/checks", tags=["Monitoring"])
def list_monitor_checks(
    principal: Principal = Depends(require_permission("services:read")),
    db: Session = Depends(get_db),
):
    checks = (
        db.query(MonitorCheck)
        .filter(MonitorCheck.organization_id == principal.organization_id)
        .order_by(MonitorCheck.check_type.asc())
        .all()
    )
    svc_map = {
        s.id: s.slug
        for s in db.query(Service).filter(Service.organization_id == principal.organization_id).all()
    }
    return [
        {
            "id": c.id,
            "service_id": c.service_id,
            "service_slug": svc_map.get(c.service_id),
            "check_type": c.check_type,
            "target": c.target,
            "interval_seconds": c.interval_seconds,
            "latency_threshold_ms": c.latency_threshold_ms,
            "enabled": c.enabled,
            "suppressed_until": c.suppressed_until.isoformat() if c.suppressed_until else None,
            "last_status": c.last_status,
            "last_latency_ms": c.last_latency_ms,
            "last_message": c.last_message,
            "last_checked_at": c.last_checked_at.isoformat() if c.last_checked_at else None,
        }
        for c in checks
    ]


@router.post("/monitoring/checks", status_code=201, tags=["Monitoring"])
def create_monitor_check(
    req: MonitorCheckCreateRequest,
    principal: Principal = Depends(require_permission("monitoring:write")),
    db: Session = Depends(get_db),
):
    svc = _resolve_service(db, principal.organization_id, req.service_id)
    if not svc:
        raise HTTPException(status_code=404, detail="Service not found")
    check = MonitorCheck(
        organization_id=principal.organization_id,
        service_id=svc.id,
        check_type=req.check_type,
        target=req.target,
        interval_seconds=req.interval_seconds,
        latency_threshold_ms=req.latency_threshold_ms,
    )
    db.add(check)
    db.flush()
    write_audit(
        db,
        organization_id=principal.organization_id,
        actor=principal.email,
        action="monitoring.check_created",
        resource_type="monitor_check",
        resource_id=check.id,
        details={"service": svc.slug, "type": req.check_type, "target": req.target},
    )
    return {"id": check.id, "service_slug": svc.slug, "check_type": check.check_type, "target": check.target}


@router.post("/monitoring/checks/{check_id}/run", tags=["Monitoring"])
async def execute_monitor_check(
    check_id: str,
    principal: Principal = Depends(require_permission("monitoring:write")),
    db: Session = Depends(get_db),
):
    check = (
        db.query(MonitorCheck)
        .filter(MonitorCheck.id == check_id, MonitorCheck.organization_id == principal.organization_id)
        .first()
    )
    if not check:
        raise HTTPException(status_code=404, detail="Monitor check not found")
    return await run_monitor_check(db, check, actor=principal.email)


@router.post("/monitoring/checks/{check_id}/suppress", tags=["Monitoring"])
def suppress_monitor_check(
    check_id: str,
    req: MonitorSuppressRequest,
    principal: Principal = Depends(require_permission("monitoring:write")),
    db: Session = Depends(get_db),
):
    check = (
        db.query(MonitorCheck)
        .filter(MonitorCheck.id == check_id, MonitorCheck.organization_id == principal.organization_id)
        .first()
    )
    if not check:
        raise HTTPException(status_code=404, detail="Monitor check not found")
    check.suppressed_until = utc_now() + timedelta(minutes=req.minutes)
    write_audit(
        db,
        organization_id=principal.organization_id,
        actor=principal.email,
        action="monitoring.alert_suppressed",
        resource_type="monitor_check",
        resource_id=check.id,
        details={"minutes": req.minutes},
    )
    return {"id": check.id, "suppressed_until": check.suppressed_until.isoformat()}


@router.get("/monitoring/scheduler/status", tags=["Monitoring"])
def scheduler_status(principal: Principal = Depends(require_permission("services:read"))):
    return monitoring_scheduler.status()


@router.post("/monitoring/run-due", tags=["Monitoring"])
async def trigger_due_probes(
    force: bool = Query(default=False),
    principal: Principal = Depends(require_permission("monitoring:write")),
    db: Session = Depends(get_db),
):
    results = await run_due_monitor_checks(
        db,
        org_id=principal.organization_id,
        force=force,
        actor=principal.email,
    )
    return {"executed": len(results), "results": results}


@router.post("/onboarding/connect-endpoint", status_code=201, tags=["Onboarding & Ingestion"])
async def connect_live_endpoint(
    req: ConnectEndpointRequest,
    principal: Principal = Depends(require_permission("services:write")),
    db: Session = Depends(get_db),
):
    """One-click live application/endpoint onboarding: register service, create check, and run first probe."""
    org_id = principal.organization_id
    if _resolve_service(db, org_id, req.id):
        raise HTTPException(status_code=409, detail="Service ID already exists in organization")

    dep_targets: list[Service] = []
    for dep_slug in req.depends_on:
        tgt = _resolve_service(db, org_id, dep_slug)
        if not tgt:
            raise HTTPException(status_code=400, detail=f"Unknown dependency '{dep_slug}'")
        dep_targets.append(tgt)

    svc = Service(
        organization_id=org_id,
        slug=req.id,
        name=req.name,
        provider=f"live-{req.check_type}",
        kind="api" if req.check_type == "http" else ("database" if req.check_type == "database" else "service"),
        environment=req.environment,
        region="external-endpoint",
        owner_team="organization-ops",
        criticality=req.criticality,
        status="healthy",
        is_simulated=False,
        endpoint=req.target,
        probe_type=req.check_type,
    )
    db.add(svc)
    db.flush()

    if dep_targets and would_create_cycle(db, org_id, svc.id, [t.id for t in dep_targets]):
        raise HTTPException(status_code=400, detail="Dependency would introduce a circular cycle")
    for tgt in dep_targets:
        db.add(ServiceDependency(organization_id=org_id, source_service_id=svc.id, target_service_id=tgt.id))

    check = MonitorCheck(
        organization_id=org_id,
        service_id=svc.id,
        check_type=req.check_type,
        target=req.target,
        interval_seconds=req.interval_seconds,
        latency_threshold_ms=req.latency_threshold_ms,
        enabled=True,
    )
    db.add(check)
    db.flush()

    probe_result = await run_monitor_check(db, check, actor=principal.email)
    write_audit(
        db,
        organization_id=org_id,
        actor=principal.email,
        action="onboarding.live_endpoint_connected",
        resource_type="service",
        resource_id=svc.id,
        details={"slug": svc.slug, "check_type": req.check_type, "target": req.target, "probe_status": probe_result["status"]},
    )
    return {"service": _serialize_service(db, svc), "monitor_check_id": check.id, "initial_probe": probe_result}


@router.post("/ingest/alert", tags=["Onboarding & Ingestion"])
def ingest_external_alert(
    req: AlertIngestRequest,
    principal: Principal = Depends(require_permission("monitoring:write")),
    db: Session = Depends(get_db),
):
    """Receive real external alerts from webhooks, Prometheus Alertmanager, Grafana, or CI scripts."""
    org_id = principal.organization_id
    now = utc_now()
    svc = _resolve_service(db, org_id, req.service_slug)
    if not svc:
        svc = Service(
            organization_id=org_id,
            slug=req.service_slug,
            name=req.service_name or req.service_slug,
            provider=req.source,
            kind="service",
            environment="production",
            region="external-webhook",
            owner_team="external-integration",
            criticality="high" if req.severity in ("SEV-1", "SEV-2") else "medium",
            status=req.status,
            is_simulated=False,
            latency_ms=req.latency_ms,
            updated_at=now,
        )
        db.add(svc)
        db.flush()
    else:
        svc.status = req.status
        svc.is_simulated = False
        if req.latency_ms is not None:
            svc.latency_ms = req.latency_ms
        svc.updated_at = now

    db.add(
        MetricSample(
            organization_id=org_id,
            service_id=svc.id,
            status=req.status,
            latency_ms=req.latency_ms,
            error_rate_pct=100.0 if req.status == "down" else (15.0 if req.status == "degraded" else 0.0),
            source=f"webhook:{req.source}",
            observed_at=now,
        )
    )

    incident_id = None
    if req.status in ("down", "degraded"):
        inc = create_incident(
            db,
            org_id=org_id,
            service_id=svc.id,
            title=req.title,
            severity=req.severity,
            actor=principal.email,
            summary={"source": req.source, "ingested_via": "webhook", **req.details},
        )
        incident_id = inc.id
    elif req.status == "healthy":
        open_incs = (
            db.query(Incident)
            .filter(
                Incident.organization_id == org_id,
                Incident.service_id == svc.id,
                Incident.status.in_(["open", "acknowledged", "investigating"]),
            )
            .all()
        )
        for open_inc in open_incs:
            update_incident(
                db,
                org_id=org_id,
                incident_id=open_inc.id,
                actor=principal.email,
                status="resolved",
                resolution_notes=f"Auto-resolved via healthy webhook signal from {req.source}: {req.title}",
            )

    write_audit(
        db,
        organization_id=org_id,
        actor=principal.email,
        action="monitoring.external_alert_ingested",
        resource_type="service",
        resource_id=svc.id,
        details={"source": req.source, "status": req.status, "incident_id": incident_id},
    )
    return {
        "status": "ingested",
        "service_slug": svc.slug,
        "service_status": svc.status,
        "incident_id": incident_id,
    }


@router.get("/metrics/{service_id}", tags=["Monitoring"])
def get_service_metrics(
    service_id: str,
    limit: int = Query(default=60, ge=1, le=500),
    principal: Principal = Depends(require_permission("services:read")),
    db: Session = Depends(get_db),
):
    svc = _resolve_service(db, principal.organization_id, service_id)
    if not svc:
        raise HTTPException(status_code=404, detail="Service not found")
    samples = (
        db.query(MetricSample)
        .filter(MetricSample.organization_id == principal.organization_id, MetricSample.service_id == svc.id)
        .order_by(MetricSample.observed_at.desc())
        .limit(limit)
        .all()
    )
    return [
        {
            "id": s.id,
            "service_id": svc.slug,
            "status": s.status,
            "latency_ms": s.latency_ms,
            "error_rate_pct": s.error_rate_pct,
            "cpu_pct": s.cpu_pct,
            "memory_pct": s.memory_pct,
            "source": s.source,
            "observed_at": s.observed_at.isoformat(),
        }
        for s in samples
    ]


# ---------------------------------------------------------------------------
# Risk Assessment
# ---------------------------------------------------------------------------
@router.get("/risk", tags=["Risk"])
def get_risk_assessment(
    principal: Principal = Depends(require_permission("risk:read")),
    db: Session = Depends(get_db),
):
    return evaluate_organization_risk(db, principal.organization_id, persist_snapshot=False)


@router.post("/risk/snapshot", tags=["Risk"])
def capture_risk_snapshot(
    principal: Principal = Depends(require_permission("risk:read")),
    db: Session = Depends(get_db),
):
    return evaluate_organization_risk(db, principal.organization_id, persist_snapshot=True)


@router.get("/risk/snapshots", tags=["Risk"])
def list_risk_snapshots(
    limit: int = Query(default=30, ge=1, le=200),
    principal: Principal = Depends(require_permission("risk:read")),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(RiskSnapshot)
        .filter(RiskSnapshot.organization_id == principal.organization_id)
        .order_by(RiskSnapshot.created_at.desc())
        .limit(limit)
        .all()
    )
    return [
        {
            "id": r.id,
            "score": r.score,
            "classification": r.classification,
            "readiness_score": r.readiness_score,
            "factors": json.loads(r.factors_json),
            "mitigations": json.loads(r.mitigations_json),
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


# ---------------------------------------------------------------------------
# Incidents
# ---------------------------------------------------------------------------
@router.get("/incidents", tags=["Incidents"])
def list_incidents(
    status: str | None = Query(default=None),
    severity: str | None = Query(default=None),
    search: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    principal: Principal = Depends(require_permission("incidents:read")),
    db: Session = Depends(get_db),
):
    q = db.query(Incident).filter(Incident.organization_id == principal.organization_id)
    if status:
        q = q.filter(Incident.status == status)
    if severity:
        q = q.filter(Incident.severity == severity)
    if search:
        like = f"%{search.strip()}%"
        q = q.filter(Incident.title.ilike(like))
    rows = q.order_by(Incident.created_at.desc()).offset(offset).limit(limit).all()
    return [serialize_incident(db, inc) for inc in rows]


@router.post("/incidents", status_code=201, tags=["Incidents"])
def create_manual_incident(
    req: IncidentCreateRequest,
    principal: Principal = Depends(require_permission("incidents:write")),
    db: Session = Depends(get_db),
):
    svc = _resolve_service(db, principal.organization_id, req.service_id) if req.service_id else None
    if req.service_id and not svc:
        raise HTTPException(status_code=404, detail="Service not found")
    inc = create_incident(
        db,
        org_id=principal.organization_id,
        service_id=svc.id if svc else None,
        title=req.title,
        severity=req.severity,
        actor=principal.email,
        summary={"source": "manual", "notes": req.summary},
        owner_email=req.owner_email,
        escalation_policy=req.escalation_policy,
    )
    return serialize_incident(db, inc)


@router.get("/incidents/{incident_id}", tags=["Incidents"])
def get_incident(
    incident_id: str,
    principal: Principal = Depends(require_permission("incidents:read")),
    db: Session = Depends(get_db),
):
    inc = (
        db.query(Incident)
        .filter(Incident.id == incident_id, Incident.organization_id == principal.organization_id)
        .first()
    )
    if not inc:
        raise HTTPException(status_code=404, detail="Incident not found")
    return serialize_incident(db, inc)


@router.patch("/incidents/{incident_id}", tags=["Incidents"])
def patch_incident(
    incident_id: str,
    req: IncidentUpdateRequest,
    principal: Principal = Depends(require_permission("incidents:write")),
    db: Session = Depends(get_db),
):
    inc = update_incident(
        db,
        org_id=principal.organization_id,
        incident_id=incident_id,
        actor=principal.email,
        status=req.status,
        severity=req.severity,
        owner_email=req.owner_email,
        root_cause=req.root_cause,
        resolution_notes=req.resolution_notes,
        escalation_policy=req.escalation_policy,
        note=req.note,
    )
    return serialize_incident(db, inc)


# ---------------------------------------------------------------------------
# Simulations, Policies, Recovery, Chaos
# ---------------------------------------------------------------------------
@router.post("/simulations/failure", tags=["Chaos & Simulation"])
def simulate_failure(
    req: FailureSimulationRequest,
    principal: Principal = Depends(require_permission("chaos:run")),
    db: Session = Depends(get_db),
):
    org_id = principal.organization_id
    svc = _resolve_service(db, org_id, req.service_id)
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
        "failed_service": _serialize_service(db, svc),
        "blast_radius": blast["affected_services"],
        "message": "Local simulation only; no external infrastructure was modified.",
    }


@router.get("/policies", tags=["Recovery"])
def list_policies(
    principal: Principal = Depends(require_permission("recovery:assess")),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(RecoveryPolicy)
        .filter(RecoveryPolicy.organization_id == principal.organization_id)
        .order_by(RecoveryPolicy.created_at.asc())
        .all()
    )
    return [
        {
            "id": p.id,
            "name": p.name,
            "description": p.description,
            "enabled": p.enabled,
            "approval_required": p.approval_required,
            "auto_failover_allowed": p.auto_failover_allowed,
            "max_replication_lag_sec": p.max_replication_lag_sec,
            "max_backup_age_hours": p.max_backup_age_hours,
        }
        for p in rows
    ]


@router.patch("/policies/{policy_id}", tags=["Recovery"])
def update_policy(
    policy_id: str,
    req: PolicyUpdateRequest,
    principal: Principal = Depends(require_permission("recovery:approve")),
    db: Session = Depends(get_db),
):
    policy = (
        db.query(RecoveryPolicy)
        .filter(RecoveryPolicy.id == policy_id, RecoveryPolicy.organization_id == principal.organization_id)
        .first()
    )
    if not policy:
        raise HTTPException(status_code=404, detail="Policy not found")
    for field in ("enabled", "approval_required", "auto_failover_allowed", "max_replication_lag_sec", "max_backup_age_hours"):
        val = getattr(req, field)
        if val is not None:
            setattr(policy, field, val)
    write_audit(
        db,
        organization_id=principal.organization_id,
        actor=principal.email,
        action="recovery.policy_updated",
        resource_type="recovery_policy",
        resource_id=policy.id,
        details=req.model_dump(exclude_none=True),
    )
    return {"id": policy.id, "enabled": policy.enabled, "approval_required": policy.approval_required}


@router.post("/recovery", tags=["Recovery"])
def recovery_endpoint(
    req: RecoveryRequest,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
):
    from backend.app.core.security import has_permission

    needed = "recovery:assess" if req.mode == "assess" else "recovery:execute"
    if not has_permission(principal.role, needed):
        raise HTTPException(status_code=403, detail=f"Forbidden: missing permission '{needed}'")
    if req.approval and req.mode != "assess" and not (
        has_permission(principal.role, "recovery:approve") or has_permission(principal.role, "recovery:execute")
    ):
        raise HTTPException(status_code=403, detail="Insufficient privileges for approved recovery execution")

    return execute_recovery_workflow(
        db,
        org_id=principal.organization_id,
        service_identifier=req.service_id,
        mode=req.mode,
        actor=principal.email,
        approval=req.approval,
        incident_id=req.incident_id,
        idempotency_key=req.idempotency_key,
    )


@router.get("/recovery-runs", tags=["Recovery"])
def list_recovery_runs(
    limit: int = Query(default=50, ge=1, le=200),
    principal: Principal = Depends(require_permission("recovery:assess")),
    db: Session = Depends(get_db),
):
    runs = (
        db.query(RecoveryRun)
        .filter(RecoveryRun.organization_id == principal.organization_id)
        .order_by(RecoveryRun.created_at.desc())
        .limit(limit)
        .all()
    )
    svc_map = {
        s.id: s.slug
        for s in db.query(Service).filter(Service.organization_id == principal.organization_id).all()
    }
    return [
        {
            "id": r.id,
            "service_id": r.service_id,
            "service_slug": svc_map.get(r.service_id),
            "incident_id": r.incident_id,
            "mode": r.mode,
            "status": r.status,
            "fencing_token": r.fencing_token,
            "approved_by": r.approved_by,
            "verification_status": r.verification_status,
            "checks": json.loads(r.checks_json),
            "steps": json.loads(r.steps_json),
            "created_at": r.created_at.isoformat(),
            "completed_at": r.completed_at.isoformat() if r.completed_at else None,
        }
        for r in runs
    ]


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


# ---------------------------------------------------------------------------
# Data Integrity, Backups, & Transaction Reconciliation
# ---------------------------------------------------------------------------
@router.get("/integrity/backups", tags=["Data Integrity"])
def list_backups(
    principal: Principal = Depends(require_permission("services:read")),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(BackupRecord)
        .filter(BackupRecord.organization_id == principal.organization_id)
        .order_by(BackupRecord.created_at.desc())
        .all()
    )
    return [
        {
            "id": b.id,
            "service_id": b.service_id,
            "snapshot_name": b.snapshot_name,
            "checksum_sha256": b.checksum_sha256,
            "size_mb": b.size_mb,
            "rpo_seconds": b.rpo_seconds,
            "verified": b.verified,
            "restore_tested": b.restore_tested,
            "created_at": b.created_at.isoformat(),
        }
        for b in rows
    ]


@router.post("/integrity/backups", status_code=201, tags=["Data Integrity"])
def create_backup(
    req: BackupCreateRequest,
    principal: Principal = Depends(require_permission("integrity:manage")),
    db: Session = Depends(get_db),
):
    rec = create_backup_snapshot(
        db,
        org_id=principal.organization_id,
        service_identifier=req.service_id,
        snapshot_name=req.snapshot_name,
        size_mb=req.size_mb,
        rpo_seconds=req.rpo_seconds,
        actor=principal.email,
    )
    return {"id": rec.id, "snapshot_name": rec.snapshot_name, "checksum_sha256": rec.checksum_sha256, "verified": rec.verified}


@router.post("/integrity/backups/{backup_id}/restore-drill", tags=["Data Integrity"])
def restore_drill(
    backup_id: str,
    principal: Principal = Depends(require_permission("integrity:manage")),
    db: Session = Depends(get_db),
):
    return run_restore_drill(db, org_id=principal.organization_id, backup_id=backup_id, actor=principal.email)


@router.get("/integrity/ledger", tags=["Data Integrity"])
def list_ledger(
    principal: Principal = Depends(require_permission("services:read")),
    db: Session = Depends(get_db),
):
    txs = (
        db.query(LedgerTransaction)
        .filter(LedgerTransaction.organization_id == principal.organization_id)
        .order_by(LedgerTransaction.created_at.desc())
        .limit(50)
        .all()
    )
    return [
        {
            "id": t.id,
            "account_id": t.account_id,
            "amount_cents": t.amount_cents,
            "idempotency_key": t.idempotency_key,
            "checksum": t.checksum,
            "reconciled": t.reconciled,
            "created_at": t.created_at.isoformat(),
        }
        for t in txs
    ]


@router.post("/integrity/ledger", status_code=201, tags=["Data Integrity"])
def create_ledger_tx(
    req: LedgerTxRequest,
    principal: Principal = Depends(require_permission("integrity:manage")),
    db: Session = Depends(get_db),
):
    return record_ledger_transaction(
        db,
        org_id=principal.organization_id,
        account_id=req.account_id,
        amount_cents=req.amount_cents,
        idempotency_key=req.idempotency_key,
        actor=principal.email,
    )


@router.get("/integrity/reconcile", tags=["Data Integrity"])
def reconcile(
    principal: Principal = Depends(require_permission("services:read")),
    db: Session = Depends(get_db),
):
    return reconcile_ledger(db, org_id=principal.organization_id)


# ---------------------------------------------------------------------------
# AI Intelligence, Analytics & Exports, Notifications, Audit, SSE, Reset
# ---------------------------------------------------------------------------
@router.get("/intelligence/insights", tags=["AI Intelligence"])
def intelligence_insights(
    principal: Principal = Depends(require_permission("risk:read")),
    db: Session = Depends(get_db),
):
    return analyze_anomalies_and_recommendations(db, principal.organization_id)


@router.get("/intelligence/calibration", tags=["AI Intelligence"])
def get_calibration(
    principal: Principal = Depends(require_permission("risk:read")),
    db: Session = Depends(get_db),
):
    return serialize_calibration(get_or_create_calibration(db, principal.organization_id))


@router.put("/intelligence/calibration", tags=["AI Intelligence"])
def put_calibration(
    req: CalibrationUpdateRequest,
    principal: Principal = Depends(require_permission("services:write")),
    db: Session = Depends(get_db),
):
    return update_calibration(
        db,
        org_id=principal.organization_id,
        actor=principal.email,
        isolation_contamination=req.isolation_contamination,
        z_score_threshold=req.z_score_threshold,
    )


@router.post("/intelligence/benchmark", tags=["AI Intelligence"])
def execute_intelligence_benchmark(
    principal: Principal = Depends(require_permission("risk:read")),
    db: Session = Depends(get_db),
):
    return run_anomaly_benchmark(db, org_id=principal.organization_id, actor=principal.email)


@router.get("/analytics/summary", tags=["Analytics"])
def analytics_summary(
    principal: Principal = Depends(require_permission("services:read")),
    db: Session = Depends(get_db),
):
    return compute_sre_analytics(db, principal.organization_id)


@router.get("/analytics/export/incidents.csv", tags=["Analytics"])
def analytics_export_csv(
    principal: Principal = Depends(require_permission("analytics:export")),
    db: Session = Depends(get_db),
):
    csv_text = export_incidents_csv(db, principal.organization_id)
    return Response(
        content=csv_text,
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="suraksha-incidents.csv"'},
    )


@router.get("/analytics/export/report.pdf", tags=["Analytics"])
def analytics_export_pdf(
    principal: Principal = Depends(require_permission("analytics:export")),
    db: Session = Depends(get_db),
):
    from backend.app.db.models import Organization

    org = db.query(Organization).filter(Organization.id == principal.organization_id).first()
    pdf_bytes = export_resilience_pdf(db, principal.organization_id, org.name if org else "Organization")
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="suraksha-resilience-report.pdf"'},
    )


@router.get("/notifications/channels", tags=["Notifications"])
def list_notification_channels(
    principal: Principal = Depends(require_permission("services:read")),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(NotificationChannel)
        .filter(NotificationChannel.organization_id == principal.organization_id)
        .order_by(NotificationChannel.created_at.desc())
        .all()
    )
    return [
        {
            "id": c.id,
            "channel_type": c.channel_type,
            "name": c.name,
            "target": c.target,
            "min_severity": c.min_severity,
            "enabled": c.enabled,
            "created_at": c.created_at.isoformat(),
        }
        for c in rows
    ]


@router.post("/notifications/channels", status_code=201, tags=["Notifications"])
def create_notification_channel(
    req: NotificationChannelCreateRequest,
    principal: Principal = Depends(require_permission("notifications:manage")),
    db: Session = Depends(get_db),
):
    ch = NotificationChannel(
        organization_id=principal.organization_id,
        channel_type=req.channel_type,
        name=req.name,
        target=req.target,
        min_severity=req.min_severity,
    )
    db.add(ch)
    db.flush()
    write_audit(
        db,
        organization_id=principal.organization_id,
        actor=principal.email,
        action="notifications.channel_created",
        resource_type="notification_channel",
        resource_id=ch.id,
        details={"type": req.channel_type, "min_severity": req.min_severity},
    )
    return {"id": ch.id, "name": ch.name, "channel_type": ch.channel_type}


@router.delete("/notifications/channels/{channel_id}", tags=["Notifications"])
def delete_notification_channel(
    channel_id: str,
    principal: Principal = Depends(require_permission("notifications:manage")),
    db: Session = Depends(get_db),
):
    ch = (
        db.query(NotificationChannel)
        .filter(NotificationChannel.id == channel_id, NotificationChannel.organization_id == principal.organization_id)
        .first()
    )
    if not ch:
        raise HTTPException(status_code=404, detail="Notification channel not found")
    db.delete(ch)
    return {"status": "deleted", "id": channel_id}


@router.get("/notifications/deliveries", tags=["Notifications"])
def list_notification_deliveries(
    principal: Principal = Depends(require_permission("services:read")),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(NotificationDelivery)
        .filter(NotificationDelivery.organization_id == principal.organization_id)
        .order_by(NotificationDelivery.created_at.desc())
        .limit(50)
        .all()
    )
    return [
        {
            "id": d.id,
            "channel_id": d.channel_id,
            "incident_id": d.incident_id,
            "status": d.status,
            "attempts": d.attempts,
            "detail": d.detail,
            "created_at": d.created_at.isoformat(),
        }
        for d in rows
    ]


@router.get("/audit", tags=["Audit"])
def list_audit_logs(
    action: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    principal: Principal = Depends(require_permission("audit:read")),
    db: Session = Depends(get_db),
):
    q = db.query(AuditLog).filter(AuditLog.organization_id == principal.organization_id)
    if action:
        q = q.filter(AuditLog.action.ilike(f"%{action.strip()}%"))
    rows = q.order_by(AuditLog.created_at.desc()).offset(offset).limit(limit).all()
    return [
        {
            "id": a.id,
            "actor": a.actor,
            "action": a.action,
            "resource_type": a.resource_type,
            "resource_id": a.resource_id,
            "details": json.loads(a.details_json or "{}"),
            "created_at": a.created_at.isoformat(),
        }
        for a in rows
    ]


@router.get("/stream/events", tags=["Observability"])
async def stream_events(principal: Principal = Depends(get_current_principal)):
    queue = event_bus.subscribe(principal.organization_id)

    async def event_generator():
        try:
            yield 'data: {"type":"stream.connected"}\n\n'
            while True:
                try:
                    msg = await asyncio.wait_for(queue.get(), timeout=15.0)
                    yield f"data: {msg}\n\n"
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            event_bus.unsubscribe(principal.organization_id, queue)

    return StreamingResponse(event_generator(), media_type="text/event-stream")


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
