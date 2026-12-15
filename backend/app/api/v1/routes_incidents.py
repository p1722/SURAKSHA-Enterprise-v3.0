"""Incident command lifecycle routes."""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from backend.app.api.deps import Principal, require_permission
from backend.app.api.v1.helpers import resolve_service
from backend.app.api.v1.schemas import IncidentCreateRequest, IncidentUpdateRequest
from backend.app.db.base import get_db
from backend.app.db.models import Incident
from backend.app.services.incidents import create_incident, serialize_incident, update_incident

router = APIRouter()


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
    svc = resolve_service(db, principal.organization_id, req.service_id) if req.service_id else None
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
