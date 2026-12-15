"""Shared service lookup and serialization helpers for API v1 routers."""

from sqlalchemy.orm import Session

from backend.app.db.models import Service, ServiceDependency


def resolve_service(db: Session, org_id: str, identifier: str) -> Service | None:
    """Resolve a service within the caller's organization by UUID or slug."""
    return (
        db.query(Service)
        .filter(Service.organization_id == org_id, (Service.id == identifier) | (Service.slug == identifier))
        .first()
    )


def serialize_service(db: Session, svc: Service) -> dict:
    """Serialize a Service ORM object including dependency slugs and linked standby."""
    deps = db.query(ServiceDependency).filter(ServiceDependency.source_service_id == svc.id).all()
    target_ids = [d.target_service_id for d in deps]
    targets = db.query(Service).filter(Service.id.in_(target_ids)).all() if target_ids else []
    standby_slug = None
    if svc.standby_service_id:
        sb = (
            db.query(Service)
            .filter(
                Service.organization_id == svc.organization_id,
                (Service.id == svc.standby_service_id) | (Service.slug == svc.standby_service_id),
            )
            .first()
        )
        standby_slug = sb.slug if sb else svc.standby_service_id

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
        "standby_service_id": standby_slug,
        "fencing_epoch": svc.fencing_epoch,
        "fencing_token": svc.fencing_token,
        "simulated_provider_healthy": svc.simulated_provider_healthy,
        "depends_on": [t.slug for t in targets],
        "updated_at": svc.updated_at.isoformat(),
    }
