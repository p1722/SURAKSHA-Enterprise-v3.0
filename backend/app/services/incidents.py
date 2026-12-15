"""Incident command lifecycle management, timeline events, and escalation."""

import json

from fastapi import HTTPException
from sqlalchemy.orm import Session

from backend.app.db.base import utc_now
from backend.app.db.models import Incident, IncidentEvent, Service
from backend.app.services.audit import write_audit
from backend.app.services.dependency import calculate_blast_radius
from backend.app.services.notifications import dispatch_incident_notifications


def create_incident(
    db: Session,
    *,
    org_id: str,
    service_id: str | None,
    title: str,
    severity: str,
    actor: str,
    summary: dict,
    owner_email: str | None = None,
    escalation_policy: str = "standard-sre",
) -> Incident:
    """Create an incident, compute dependency context, record timeline event, and notify."""
    blast = calculate_blast_radius(db, org_id, service_id) if service_id else None
    enriched_summary = dict(summary)
    if blast:
        enriched_summary["affected_services"] = [a["slug"] for a in blast["affected_services"]]
        enriched_summary["critical_impacted"] = blast["critical_services_impacted"]

    inc = Incident(
        organization_id=org_id,
        service_id=service_id,
        title=title,
        severity=severity,
        status="open",
        owner_email=owner_email,
        escalation_policy=escalation_policy,
        summary_json=json.dumps(enriched_summary),
    )
    db.add(inc)
    db.flush()

    db.add(
        IncidentEvent(
            incident_id=inc.id,
            actor=actor,
            event_type="created",
            message=f"Incident created with severity {severity}: {title}",
        )
    )
    write_audit(
        db,
        organization_id=org_id,
        actor=actor,
        action="incident.created",
        resource_type="incident",
        resource_id=inc.id,
        details={"severity": severity, "service_id": service_id, "title": title},
    )
    dispatch_incident_notifications(db, org_id=org_id, incident=inc)
    return inc


def update_incident(
    db: Session,
    *,
    org_id: str,
    incident_id: str,
    actor: str,
    status: str | None = None,
    severity: str | None = None,
    owner_email: str | None = None,
    root_cause: str | None = None,
    resolution_notes: str | None = None,
    escalation_policy: str | None = None,
    note: str | None = None,
) -> Incident:
    """Transition an incident state and append immutable timeline + audit events."""
    inc = db.query(Incident).filter(Incident.id == incident_id, Incident.organization_id == org_id).first()
    if not inc:
        raise HTTPException(status_code=404, detail="Incident not found")

    now = utc_now()
    changes = {}
    if status and status != inc.status:
        inc.status = status
        changes["status"] = status
        if status == "acknowledged" and not inc.acknowledged_at:
            inc.acknowledged_at = now
        if status in ("resolved", "closed"):
            if not inc.acknowledged_at:
                inc.acknowledged_at = now
            inc.resolved_at = now
        elif status == "open":
            inc.resolved_at = None

    if severity and severity != inc.severity:
        inc.severity = severity
        changes["severity"] = severity
    if owner_email is not None and owner_email != inc.owner_email:
        inc.owner_email = owner_email or None
        changes["owner_email"] = inc.owner_email
    if root_cause is not None:
        inc.root_cause = root_cause
        changes["root_cause_updated"] = True
    if resolution_notes is not None:
        inc.resolution_notes = resolution_notes
        changes["resolution_notes_updated"] = True
    if escalation_policy is not None:
        inc.escalation_policy = escalation_policy
        changes["escalation_policy"] = escalation_policy

    msg = note or (f"Updated fields: {', '.join(changes.keys())}" if changes else "Incident note recorded")
    db.add(
        IncidentEvent(
            incident_id=inc.id,
            actor=actor,
            event_type="updated" if not status else f"status:{status}",
            message=msg,
        )
    )
    db.flush()

    write_audit(
        db,
        organization_id=org_id,
        actor=actor,
        action="incident.updated",
        resource_type="incident",
        resource_id=inc.id,
        details=changes or {"note": msg},
    )
    return inc


def serialize_incident(db: Session, inc: Incident) -> dict:
    """Serialize an incident along with its timeline events and service slug."""
    events = (
        db.query(IncidentEvent)
        .filter(IncidentEvent.incident_id == inc.id)
        .order_by(IncidentEvent.created_at.asc())
        .all()
    )
    svc = (
        db.query(Service)
        .filter(Service.id == inc.service_id, Service.organization_id == inc.organization_id)
        .first()
        if inc.service_id
        else None
    )
    return {
        "id": inc.id,
        "organization_id": inc.organization_id,
        "service_id": inc.service_id,
        "service_slug": svc.slug if svc else None,
        "service_name": svc.name if svc else None,
        "title": inc.title,
        "severity": inc.severity,
        "status": inc.status,
        "owner_email": inc.owner_email,
        "escalation_policy": inc.escalation_policy,
        "summary": json.loads(inc.summary_json or "{}"),
        "root_cause": inc.root_cause,
        "resolution_notes": inc.resolution_notes,
        "acknowledged_at": inc.acknowledged_at.isoformat() if inc.acknowledged_at else None,
        "resolved_at": inc.resolved_at.isoformat() if inc.resolved_at else None,
        "created_at": inc.created_at.isoformat(),
        "timeline": [
            {
                "id": e.id,
                "actor": e.actor,
                "event_type": e.event_type,
                "message": e.message,
                "created_at": e.created_at.isoformat(),
            }
            for e in events
        ],
    }
