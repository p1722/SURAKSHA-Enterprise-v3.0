"""Real-time monitoring probes (HTTP, TCP, DNS, DB), alert correlation, and Prometheus metrics."""

import asyncio
from datetime import timedelta, timezone
import json
import socket
import time

import httpx
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, generate_latest
from sqlalchemy import text
from sqlalchemy.orm import Session

from backend.app.core.events import event_bus
from backend.app.db.base import session_scope, utc_now
from backend.app.db.models import Incident, IncidentEvent, MetricSample, MonitorCheck, Service
from backend.app.services.audit import write_audit
from backend.app.services.notifications import dispatch_incident_notifications

PROBE_COUNTER = Counter("suraksha_monitor_probes_total", "Total active monitoring probes executed", ["check_type", "status"])
SERVICE_STATUS_GAUGE = Gauge("suraksha_services_by_status", "Service count grouped by status", ["status"])
OPEN_INCIDENTS_GAUGE = Gauge("suraksha_open_incidents", "Total open incidents")


def _sev_for_criticality(criticality: str) -> str:
    return {"critical": "SEV-1", "high": "SEV-2", "medium": "SEV-3"}.get(criticality, "SEV-4")


async def execute_probe(check_type: str, target: str, db: Session) -> tuple[str, float | None, str]:
    """Run an actual network/DB probe and return (status, latency_ms, message)."""
    start = time.perf_counter()
    try:
        if check_type == "http":
            async with httpx.AsyncClient(timeout=4.0, follow_redirects=True) as client:
                resp = await client.get(target)
            latency_ms = round((time.perf_counter() - start) * 1000.0, 2)
            if 200 <= resp.status_code < 400:
                return "healthy", latency_ms, f"HTTP {resp.status_code} in {latency_ms}ms"
            return "degraded", latency_ms, f"HTTP {resp.status_code} returned"

        if check_type == "tcp":
            host, _, port_str = target.rpartition(":")
            if not host or not port_str.isdigit():
                return "down", None, "Invalid TCP target format (expected host:port)"
            reader, writer = await asyncio.wait_for(asyncio.open_connection(host, int(port_str)), timeout=3.0)
            writer.close()
            try:
                await writer.wait_closed()
            except Exception:
                pass
            latency_ms = round((time.perf_counter() - start) * 1000.0, 2)
            return "healthy", latency_ms, f"TCP handshake succeeded in {latency_ms}ms"

        if check_type == "dns":
            host = target.split(":")[0].strip()
            loop = asyncio.get_running_loop()
            infos = await asyncio.wait_for(loop.getaddrinfo(host, None), timeout=3.0)
            latency_ms = round((time.perf_counter() - start) * 1000.0, 2)
            addrs = sorted({info[4][0] for info in infos})
            return "healthy", latency_ms, f"Resolved {host} -> {', '.join(addrs[:3])} in {latency_ms}ms"

        if check_type == "database":
            db.execute(text("SELECT 1"))
            latency_ms = round((time.perf_counter() - start) * 1000.0, 2)
            return "healthy", latency_ms, f"Database SELECT 1 succeeded in {latency_ms}ms"

        return "down", None, f"Unsupported probe type: {check_type}"
    except Exception as exc:
        return "down", None, f"{check_type.upper()} probe failed: {exc}"


async def run_monitor_check(db: Session, check: MonitorCheck, actor: str = "monitoring-engine") -> dict:
    """Execute a configured MonitorCheck, store metrics, and correlate incidents on failure."""
    now = utc_now()
    svc = db.query(Service).filter(Service.id == check.service_id, Service.organization_id == check.organization_id).first()
    if not svc:
        return {"id": check.id, "status": "skipped", "message": "Associated service missing"}

    status, latency_ms, message = await execute_probe(check.check_type, check.target, db)
    if status == "healthy" and latency_ms is not None and latency_ms > check.latency_threshold_ms:
        status = "degraded"
        message = f"{message} (exceeded threshold {check.latency_threshold_ms}ms)"

    PROBE_COUNTER.labels(check_type=check.check_type, status=status).inc()

    check.last_status = status
    check.last_latency_ms = latency_ms
    check.last_message = message
    check.last_checked_at = now

    svc.status = status
    svc.latency_ms = latency_ms
    svc.is_simulated = False
    svc.updated_at = now

    sample = MetricSample(
        organization_id=check.organization_id,
        service_id=svc.id,
        status=status,
        latency_ms=latency_ms,
        error_rate_pct=100.0 if status == "down" else (12.0 if status == "degraded" else 0.0),
        source=f"probe:{check.check_type}",
        observed_at=now,
    )
    db.add(sample)

    suppressed = False
    if check.suppressed_until:
        sup_ts = check.suppressed_until if check.suppressed_until.tzinfo else check.suppressed_until.replace(tzinfo=timezone.utc)
        suppressed = sup_ts > now

    correlated_incident_id = None
    if status in ("down", "degraded") and not suppressed:
        existing_open = (
            db.query(Incident)
            .filter(
                Incident.organization_id == check.organization_id,
                Incident.service_id == svc.id,
                Incident.status.in_(["open", "acknowledged", "investigating"]),
            )
            .first()
        )
        if not existing_open:
            sev = _sev_for_criticality(svc.criticality)
            inc = Incident(
                organization_id=check.organization_id,
                service_id=svc.id,
                title=f"Monitor alert: {svc.name} ({status})",
                severity=sev,
                status="open",
                summary_json=json.dumps(
                    {
                        "source": "active_monitor",
                        "check_type": check.check_type,
                        "target": check.target,
                        "message": message,
                    }
                ),
            )
            db.add(inc)
            db.flush()
            db.add(
                IncidentEvent(
                    incident_id=inc.id,
                    actor=actor,
                    event_type="created",
                    message=f"Correlated from {check.check_type} check: {message}",
                )
            )
            correlated_incident_id = inc.id
            dispatch_incident_notifications(db, org_id=check.organization_id, incident=inc)

    event_bus.publish(
        "monitoring.probe_completed",
        {"service": svc.slug, "status": status, "latency_ms": latency_ms, "incident_id": correlated_incident_id},
        org_id=check.organization_id,
    )

    write_audit(
        db,
        organization_id=check.organization_id,
        actor=actor,
        action="monitoring.check_executed",
        resource_type="monitor_check",
        resource_id=check.id,
        details={"service": svc.slug, "status": status, "latency_ms": latency_ms, "incident_id": correlated_incident_id},
    )
    return {
        "check_id": check.id,
        "service_id": svc.id,
        "service_slug": svc.slug,
        "status": status,
        "latency_ms": latency_ms,
        "message": message,
        "suppressed": suppressed,
        "correlated_incident_id": correlated_incident_id,
    }


def render_prometheus_metrics(db: Session, org_id: str | None = None) -> tuple[bytes, str]:
    """Update service status gauges scoped to an organization and render Prometheus format."""
    svc_q = db.query(Service.status)
    inc_q = db.query(Incident).filter(Incident.status.in_(["open", "acknowledged", "investigating"]))
    if org_id:
        svc_q = svc_q.filter(Service.organization_id == org_id)
        inc_q = inc_q.filter(Incident.organization_id == org_id)
    rows = svc_q.all()
    counts = {"healthy": 0, "degraded": 0, "down": 0, "standby": 0}
    for (st,) in rows:
        counts[st] = counts.get(st, 0) + 1
    for st, val in counts.items():
        SERVICE_STATUS_GAUGE.labels(status=st).set(val)
    OPEN_INCIDENTS_GAUGE.set(inc_q.count())
    return generate_latest(), CONTENT_TYPE_LATEST


def _is_check_due(check: MonitorCheck, now) -> bool:
    if not check.enabled:
        return False
    if check.last_checked_at is None:
        return True
    last_ts = check.last_checked_at if check.last_checked_at.tzinfo else check.last_checked_at.replace(tzinfo=timezone.utc)
    return (now - last_ts) >= timedelta(seconds=max(5, check.interval_seconds))


async def run_due_monitor_checks(
    db: Session,
    *,
    org_id: str | None = None,
    force: bool = False,
    actor: str = "monitoring-scheduler",
) -> list[dict]:
    """Execute all enabled monitor checks that are due (or all enabled checks when force=True)."""
    now = utc_now()
    query = db.query(MonitorCheck).filter(MonitorCheck.enabled.is_(True))
    if org_id:
        query = query.filter(MonitorCheck.organization_id == org_id)
    checks = query.all()

    results = []
    for chk in checks:
        if force or _is_check_due(chk, now):
            res = await run_monitor_check(db, chk, actor=actor)
            results.append(res)
    return results


class MonitoringScheduler:
    """Async background loop running due monitoring probes on configured intervals."""

    def __init__(self) -> None:
        self._task: asyncio.Task | None = None
        self.running: bool = False
        self.last_tick_at: str | None = None
        self.total_cycles: int = 0
        self.last_executed_count: int = 0
        self.last_error: str | None = None

    async def start(self, tick_seconds: int = 10) -> None:
        if self._task and not self._task.done():
            return
        self.running = True
        self._task = asyncio.create_task(self._loop(max(2, tick_seconds)))

    async def stop(self) -> None:
        self.running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def _loop(self, tick_seconds: int) -> None:
        while self.running:
            try:
                with session_scope() as db:
                    results = await run_due_monitor_checks(db, actor="monitoring-scheduler")
                    self.last_executed_count = len(results)
                self.last_tick_at = utc_now().isoformat()
                self.total_cycles += 1
                self.last_error = None
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self.last_error = str(exc)
            await asyncio.sleep(tick_seconds)

    def status(self) -> dict:
        return {
            "running": self.running,
            "last_tick_at": self.last_tick_at,
            "total_cycles": self.total_cycles,
            "last_executed_count": self.last_executed_count,
            "last_error": self.last_error,
        }


monitoring_scheduler = MonitoringScheduler()
