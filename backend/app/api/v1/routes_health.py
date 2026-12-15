"""Platform health, readiness, overview, and Prometheus metrics endpoints."""

from fastapi import APIRouter, Depends, Response
from sqlalchemy import text
from sqlalchemy.orm import Session

from backend.app.api.deps import Principal, require_permission
from backend.app.core.config import get_settings
from backend.app.db.base import get_db, utc_now
from backend.app.db.models import Incident, Service
from backend.app.services.monitoring import render_prometheus_metrics
from backend.app.services.risk import evaluate_organization_risk

router = APIRouter()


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
def prometheus_metrics(
    principal: Principal = Depends(require_permission("services:read")),
    db: Session = Depends(get_db),
):
    payload, media_type = render_prometheus_metrics(db, org_id=principal.organization_id)
    return Response(content=payload, media_type=media_type)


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
