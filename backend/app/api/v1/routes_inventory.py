"""Service inventory, live endpoint onboarding, and cloud/Docker discovery routes."""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from backend.app.api.deps import Principal, require_permission
from backend.app.api.v1.helpers import resolve_service, serialize_service
from backend.app.api.v1.schemas import (
    ConnectEndpointRequest,
    DiscoveryRunRequest,
    ServiceCreateRequest,
    ServiceUpdateRequest,
)
from backend.app.db.base import get_db, utc_now
from backend.app.db.models import CloudIntegration, MetricSample, MonitorCheck, Service, ServiceDependency
from backend.app.services.audit import write_audit
from backend.app.services.dependency import would_create_cycle
from backend.app.services.discovery import inspect_cloud_adapter, run_provider_discovery
from backend.app.services.monitoring import run_monitor_check

router = APIRouter()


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
    return [serialize_service(db, s) for s in rows]


@router.post("/services", tags=["Inventory"])
def create_service(
    req: ServiceCreateRequest,
    principal: Principal = Depends(require_permission("services:write")),
    db: Session = Depends(get_db),
):
    org_id = principal.organization_id
    if resolve_service(db, org_id, req.id):
        raise HTTPException(status_code=409, detail="Service ID already exists in organization")

    dep_targets: list[Service] = []
    for dep_slug in req.depends_on:
        if dep_slug == req.id:
            raise HTTPException(status_code=400, detail="Self-dependency is not allowed")
        tgt = resolve_service(db, org_id, dep_slug)
        if not tgt:
            raise HTTPException(status_code=400, detail=f"Unknown dependency '{dep_slug}'")
        dep_targets.append(tgt)

    standby_id = None
    if req.standby_service_id:
        sb = resolve_service(db, org_id, req.standby_service_id)
        if not sb:
            raise HTTPException(status_code=400, detail=f"Unknown standby service '{req.standby_service_id}'")
        if sb.slug == req.id:
            raise HTTPException(status_code=400, detail="Service cannot be its own standby")
        standby_id = sb.id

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
        standby_service_id=standby_id,
        latency_ms=15.0 if req.kind != "recovery" else 0.0,
    )
    db.add(svc)
    db.flush()

    if dep_targets and would_create_cycle(db, org_id, svc.id, [t.id for t in dep_targets]):
        raise HTTPException(status_code=400, detail="Dependency would introduce a circular cycle")

    for tgt in dep_targets:
        db.add(ServiceDependency(organization_id=org_id, source_service_id=svc.id, target_service_id=tgt.id))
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
        details={"slug": svc.slug, "depends_on": req.depends_on, "standby": req.standby_service_id},
    )
    return {"status": "registered", "service_id": svc.slug, "service": serialize_service(db, svc)}


@router.patch("/services/{service_id}", tags=["Inventory"])
def update_service_metadata(
    service_id: str,
    req: ServiceUpdateRequest,
    principal: Principal = Depends(require_permission("services:write")),
    db: Session = Depends(get_db),
):
    org_id = principal.organization_id
    svc = resolve_service(db, org_id, service_id)
    if not svc:
        raise HTTPException(status_code=404, detail="Service not found")
    if req.standby_service_id is not None:
        if req.standby_service_id == "":
            svc.standby_service_id = None
        else:
            sb = resolve_service(db, org_id, req.standby_service_id)
            if not sb or sb.id == svc.id:
                raise HTTPException(status_code=400, detail="Invalid standby service reference")
            svc.standby_service_id = sb.id
    if req.simulated_provider_healthy is not None:
        svc.simulated_provider_healthy = req.simulated_provider_healthy
    if req.replication_lag_sec is not None:
        svc.replication_lag_sec = req.replication_lag_sec
    svc.updated_at = utc_now()
    db.flush()
    write_audit(
        db,
        organization_id=org_id,
        actor=principal.email,
        action="service.updated",
        resource_type="service",
        resource_id=svc.id,
        details=req.model_dump(exclude_none=True),
    )
    return serialize_service(db, svc)


@router.delete("/services/{service_id}", tags=["Inventory"])
def delete_service(
    service_id: str,
    principal: Principal = Depends(require_permission("services:write")),
    db: Session = Depends(get_db),
):
    org_id = principal.organization_id
    svc = resolve_service(db, org_id, service_id)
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


@router.post("/onboarding/connect-endpoint", status_code=201, tags=["Onboarding & Ingestion"])
async def connect_live_endpoint(
    req: ConnectEndpointRequest,
    principal: Principal = Depends(require_permission("services:write")),
    db: Session = Depends(get_db),
):
    org_id = principal.organization_id
    if resolve_service(db, org_id, req.id):
        raise HTTPException(status_code=409, detail="Service ID already exists in organization")

    dep_targets: list[Service] = []
    for dep_slug in req.depends_on:
        tgt = resolve_service(db, org_id, dep_slug)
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
    return {"service": serialize_service(db, svc), "monitor_check_id": check.id, "initial_probe": probe_result}
