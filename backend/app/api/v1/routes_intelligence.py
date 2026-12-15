"""Risk, AI calibration/benchmark, data integrity, analytics exports, notifications, and audit log routes."""

import json

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.orm import Session

from backend.app.api.deps import Principal, require_permission
from backend.app.api.v1.schemas import (
    BackupCreateRequest,
    CalibrationUpdateRequest,
    LedgerTxRequest,
    NotificationChannelCreateRequest,
)
from backend.app.db.base import get_db
from backend.app.db.models import (
    AuditLog,
    BackupRecord,
    LedgerTransaction,
    NotificationChannel,
    NotificationDelivery,
    Organization,
    RiskSnapshot,
)
from backend.app.services.ai_intelligence import analyze_anomalies_and_recommendations
from backend.app.services.analytics import compute_sre_analytics, export_incidents_csv, export_resilience_pdf
from backend.app.services.audit import write_audit
from backend.app.services.calibration import (
    get_or_create_calibration,
    run_anomaly_benchmark,
    serialize_calibration,
    update_calibration,
)
from backend.app.services.data_integrity import (
    create_backup_snapshot,
    reconcile_ledger,
    record_ledger_transaction,
    run_restore_drill,
)
from backend.app.services.risk import evaluate_organization_risk

router = APIRouter()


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
