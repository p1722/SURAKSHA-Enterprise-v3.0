"""Audit logging and real-time event emission helpers."""

import json
from typing import Any

from sqlalchemy.orm import Session

from backend.app.core.events import event_bus
from backend.app.db.models import AuditLog


def write_audit(
    db: Session,
    *,
    organization_id: str,
    actor: str,
    action: str,
    resource_type: str = "system",
    resource_id: str | None = None,
    details: dict[str, Any] | None = None,
    emit_event: bool = True,
) -> AuditLog:
    """Persist an organization-scoped audit record and optionally broadcast via SSE."""
    entry = AuditLog(
        organization_id=organization_id,
        actor=actor,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        details_json=json.dumps(details or {}),
    )
    db.add(entry)
    db.flush()
    if emit_event:
        event_bus.publish(
            action,
            {
                "audit_id": entry.id,
                "actor": actor,
                "resource_type": resource_type,
                "resource_id": resource_id,
                "details": details or {},
            },
            org_id=organization_id,
        )
    return entry
