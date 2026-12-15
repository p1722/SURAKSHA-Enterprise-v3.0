"""Active monitoring checks, scheduler triggers, telemetry metrics, webhook alert ingestion, and SSE stream."""

import asyncio
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from backend.app.api.deps import Principal, get_current_principal, get_sse_principal, require_permission
from backend.app.api.v1.helpers import resolve_service
from backend.app.api.v1.schemas import AlertIngestRequest, MonitorCheckCreateRequest, MonitorSuppressRequest
from backend.app.core.events import event_bus
from backend.app.core.security import create_sse_ticket
from backend.app.db.base import get_db, utc_now
from backend.app.db.models import Incident, MetricSample, MonitorCheck, Service
from backend.app.services.audit import write_audit
from backend.app.services.incidents import create_incident, update_incident
from backend.app.services.monitoring import monitoring_scheduler, run_due_monitor_checks, run_monitor_check

router = APIRouter()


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
    svc = resolve_service(db, principal.organization_id, req.service_id)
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
    results = await run_due_monitor_checks(db, org_id=principal.organization_id, force=force, actor=principal.email)
    return {"executed": len(results), "results": results}


@router.get("/metrics/{service_id}", tags=["Monitoring"])
def get_service_metrics(
    service_id: str,
    limit: int = Query(default=60, ge=1, le=500),
    principal: Principal = Depends(require_permission("services:read")),
    db: Session = Depends(get_db),
):
    svc = resolve_service(db, principal.organization_id, service_id)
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


@router.post("/ingest/alert", tags=["Onboarding & Ingestion"])
def ingest_external_alert(
    req: AlertIngestRequest,
    principal: Principal = Depends(require_permission("monitoring:write")),
    db: Session = Depends(get_db),
):
    org_id = principal.organization_id
    now = utc_now()
    svc = resolve_service(db, org_id, req.service_slug)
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


@router.post("/stream/ticket", tags=["Observability"])
def issue_sse_ticket(principal: Principal = Depends(require_permission("services:read"))):
    """Exchange an Authorization header for a 30s single-use SSE ticket (keeps JWTs out of URLs)."""
    ticket = create_sse_ticket(
        user_id=principal.user_id,
        org_id=principal.organization_id,
        role=principal.role,
        email=principal.email,
    )
    return {"ticket": ticket, "expires_in_seconds": 30}


@router.get("/stream/events", tags=["Observability"])
async def stream_events(principal: Principal = Depends(get_sse_principal)):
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
