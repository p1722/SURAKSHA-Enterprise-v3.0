"""Severity-based notification delivery for Email, Slack, Microsoft Teams, and Webhooks."""

from email.message import EmailMessage
import smtplib

import httpx
from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.db.models import Incident, NotificationChannel, NotificationDelivery

SEVERITY_RANK = {"SEV-1": 1, "SEV-2": 2, "SEV-3": 3, "SEV-4": 4}


def _severity_matches(incident_sev: str, min_sev: str) -> bool:
    return SEVERITY_RANK.get(incident_sev, 4) <= SEVERITY_RANK.get(min_sev, 2)


def _send_http_notification(channel_type: str, target: str, payload: dict) -> tuple[bool, str]:
    if not (target.startswith("http://") or target.startswith("https://")):
        return False, "skipped_invalid_or_unconfigured_url"
    body = (
        {"text": f"[{payload['severity']}] {payload['title']} (status={payload['status']})"}
        if channel_type in ("slack", "teams")
        else payload
    )
    try:
        with httpx.Client(timeout=2.5) as client:
            resp = client.post(target, json=body)
        if 200 <= resp.status_code < 300:
            return True, f"HTTP {resp.status_code}"
        return False, f"HTTP {resp.status_code}"
    except Exception as exc:
        return False, str(exc)


def _send_email_notification(target: str, payload: dict) -> tuple[bool, str]:
    settings = get_settings()
    if not settings.smtp_host:
        return False, "skipped_smtp_unconfigured"
    msg = EmailMessage()
    msg["Subject"] = f"[SURAKSHA {payload['severity']}] {payload['title']}"
    msg["From"] = settings.smtp_from
    msg["To"] = target
    msg.set_content(f"Incident ID: {payload['incident_id']}\nSeverity: {payload['severity']}\nStatus: {payload['status']}")
    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=4) as smtp:
            if settings.smtp_user and settings.smtp_password:
                smtp.starttls()
                smtp.login(settings.smtp_user, settings.smtp_password)
            smtp.send_message(msg)
        return True, "smtp_sent"
    except Exception as exc:
        return False, str(exc)


def dispatch_incident_notifications(db: Session, *, org_id: str, incident: Incident) -> list[dict]:
    """Dispatch notifications to enabled org channels matching the incident severity threshold."""
    channels = (
        db.query(NotificationChannel)
        .filter(NotificationChannel.organization_id == org_id, NotificationChannel.enabled.is_(True))
        .all()
    )
    results = []
    payload = {
        "incident_id": incident.id,
        "title": incident.title,
        "severity": incident.severity,
        "status": incident.status,
    }
    for ch in channels:
        if not _severity_matches(incident.severity, ch.min_severity):
            continue
        attempts = 1
        if ch.channel_type == "email":
            ok, detail = _send_email_notification(ch.target, payload)
        else:
            ok, detail = _send_http_notification(ch.channel_type, ch.target, payload)
            if not ok and not detail.startswith("skipped_"):
                attempts = 2
                ok, detail = _send_http_notification(ch.channel_type, ch.target, payload)

        status = "delivered" if ok else ("skipped_unconfigured" if detail.startswith("skipped_") else "failed")
        rec = NotificationDelivery(
            organization_id=org_id,
            channel_id=ch.id,
            incident_id=incident.id,
            status=status,
            attempts=attempts,
            detail=detail,
        )
        db.add(rec)
        results.append({"channel_id": ch.id, "channel_type": ch.channel_type, "status": status, "detail": detail})
    db.flush()
    return results
