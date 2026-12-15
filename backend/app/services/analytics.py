"""Analytics, SRE reliability metrics (MTTD/MTTR/RTO/RPO), CSV, and PDF report generation."""

import csv
from datetime import timezone
import io

from fpdf import FPDF
from sqlalchemy.orm import Session

from backend.app.db.models import BackupRecord, ChaosExperiment, Incident, RecoveryRun, Service
from backend.app.services.risk import evaluate_organization_risk


def _to_utc(dt):
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def compute_sre_analytics(db: Session, org_id: str) -> dict:
    """Compute organization availability, MTTD, MTTR, RTO/RPO, and recovery success metrics."""
    services = db.query(Service).filter(Service.organization_id == org_id).all()
    active = [s for s in services if s.status != "standby"]
    incidents = db.query(Incident).filter(Incident.organization_id == org_id).all()
    runs = db.query(RecoveryRun).filter(RecoveryRun.organization_id == org_id).all()
    backups = db.query(BackupRecord).filter(BackupRecord.organization_id == org_id).all()
    chaos_runs = db.query(ChaosExperiment).filter(ChaosExperiment.organization_id == org_id).all()

    avg_availability = round(sum(s.availability_pct for s in active) / max(1, len(active)), 3)

    mttd_minutes = []
    mttr_minutes = []
    for inc in incidents:
        created = _to_utc(inc.created_at)
        if inc.acknowledged_at:
            mttd_minutes.append(max(0.0, (_to_utc(inc.acknowledged_at) - created).total_seconds() / 60.0))
        if inc.resolved_at:
            mttr_minutes.append(max(0.0, (_to_utc(inc.resolved_at) - created).total_seconds() / 60.0))

    exec_runs = [r for r in runs if r.mode != "assess"]
    successful_runs = [r for r in exec_runs if r.verification_status in ("verified", "verified_isolated")]
    rto_seconds = [
        max(0.0, (_to_utc(r.completed_at) - _to_utc(r.created_at)).total_seconds())
        for r in successful_runs
        if r.completed_at
    ]

    avg_rpo_sec = round(sum(b.rpo_seconds for b in backups) / max(1, len(backups)), 1) if backups else None
    verified_backups = sum(1 for b in backups if b.verified)

    risk_summary = evaluate_organization_risk(db, org_id, persist_snapshot=False)

    return {
        "availability_pct": avg_availability,
        "services_total": len(services),
        "incident_total": len(incidents),
        "open_incidents": sum(1 for i in incidents if i.status in ("open", "acknowledged", "investigating")),
        "resolved_incidents": sum(1 for i in incidents if i.status in ("resolved", "closed")),
        "mttd_minutes": round(sum(mttd_minutes) / len(mttd_minutes), 2) if mttd_minutes else 0.0,
        "mttr_minutes": round(sum(mttr_minutes) / len(mttr_minutes), 2) if mttr_minutes else 0.0,
        "actual_rto_seconds": round(sum(rto_seconds) / len(rto_seconds), 2) if rto_seconds else 0.0,
        "actual_rpo_seconds": avg_rpo_sec,
        "recovery_executions": len(exec_runs),
        "recovery_success_rate_pct": round((len(successful_runs) / len(exec_runs)) * 100.0, 1) if exec_runs else 100.0,
        "verified_backups": verified_backups,
        "total_backups": len(backups),
        "chaos_drills_total": len(chaos_runs),
        "readiness_score": risk_summary["readiness_score"],
        "risk_score": risk_summary["organization_risk_score"],
    }


def export_incidents_csv(db: Session, org_id: str) -> str:
    """Export organization incidents as RFC-4180 CSV text."""
    incidents = (
        db.query(Incident)
        .filter(Incident.organization_id == org_id)
        .order_by(Incident.created_at.desc())
        .all()
    )
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["id", "title", "severity", "status", "owner_email", "created_at", "resolved_at", "root_cause"])
    for inc in incidents:
        writer.writerow(
            [
                inc.id,
                inc.title,
                inc.severity,
                inc.status,
                inc.owner_email or "",
                inc.created_at.isoformat(),
                inc.resolved_at.isoformat() if inc.resolved_at else "",
                inc.root_cause or "",
            ]
        )
    return buf.getvalue()


def export_resilience_pdf(db: Session, org_id: str, org_name: str) -> bytes:
    """Generate a downloadable executive resilience PDF report via fpdf2."""
    analytics = compute_sre_analytics(db, org_id)
    incidents = (
        db.query(Incident)
        .filter(Incident.organization_id == org_id)
        .order_by(Incident.created_at.desc())
        .limit(15)
        .all()
    )

    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 16)
    pdf.cell(0, 10, f"SURAKSHA Enterprise v3.0 - Resilience Report ({org_name})", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 10)
    pdf.cell(
        0,
        7,
        "Disclaimer: Local simulation & engineering indicators only; not an independent compliance certification.",
        new_x="LMARGIN",
        new_y="NEXT",
    )
    pdf.ln(4)

    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(0, 8, "Executive Reliability Metrics", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 10)
    metrics_lines = [
        f"Readiness Score: {analytics['readiness_score']}%   |   Risk Score: {analytics['risk_score']}/100",
        f"Average Availability: {analytics['availability_pct']}%   |   Services Monitored: {analytics['services_total']}",
        f"Open Incidents: {analytics['open_incidents']}   |   Resolved Incidents: {analytics['resolved_incidents']}",
        f"MTTD: {analytics['mttd_minutes']} min   |   MTTR: {analytics['mttr_minutes']} min",
        f"Actual RTO: {analytics['actual_rto_seconds']} s   |   Backup RPO: {analytics['actual_rpo_seconds']} s",
        f"Recovery Success Rate: {analytics['recovery_success_rate_pct']}%   |   Chaos Drills: {analytics['chaos_drills_total']}",
    ]
    for line in metrics_lines:
        pdf.cell(0, 6, line, new_x="LMARGIN", new_y="NEXT")

    pdf.ln(5)
    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(0, 8, "Recent Incidents", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 9)
    if not incidents:
        pdf.cell(0, 6, "No incidents recorded.", new_x="LMARGIN", new_y="NEXT")
    else:
        for inc in incidents:
            pdf.cell(
                0,
                6,
                f"[{inc.severity}] {inc.title[:70]} ({inc.status}) - {inc.created_at.strftime('%Y-%m-%d %H:%M UTC')}",
                new_x="LMARGIN",
                new_y="NEXT",
            )

    return bytes(pdf.output())
