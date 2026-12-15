"""Recovery Intelligence & Orchestration Engine with separation-of-duties, fencing, live verification, and snapshot rollback."""

from datetime import timezone
import json
import subprocess
import uuid

from fastapi import HTTPException
from sqlalchemy.orm import Session

from backend.app.db.base import utc_now
from backend.app.db.models import (
    BackupRecord,
    Incident,
    IncidentEvent,
    MetricSample,
    MonitorCheck,
    RecoveryPolicy,
    RecoveryRun,
    Service,
    ServiceDependency,
)
from backend.app.services.audit import write_audit
from backend.app.services.monitoring import execute_probe


def _find_service(db: Session, org_id: str, service_identifier: str) -> Service:
    svc = (
        db.query(Service)
        .filter(
            Service.organization_id == org_id,
            (Service.id == service_identifier) | (Service.slug == service_identifier),
        )
        .first()
    )
    if not svc:
        raise HTTPException(status_code=404, detail="Service not found")
    return svc


def _find_linked_standby(db: Session, org_id: str, target: Service) -> Service | None:
    """Resolve the standby explicitly linked to target (never fall back to arbitrary org standbys)."""
    if target.standby_service_id:
        linked = (
            db.query(Service)
            .filter(
                Service.organization_id == org_id,
                (Service.id == target.standby_service_id) | (Service.slug == target.standby_service_id),
            )
            .first()
        )
        if linked and linked.id != target.id:
            return linked

    dep = (
        db.query(ServiceDependency)
        .filter(
            ServiceDependency.organization_id == org_id,
            ServiceDependency.target_service_id == target.id,
            ServiceDependency.dependency_type == "standby_for",
        )
        .first()
    )
    if dep:
        linked = db.query(Service).filter(Service.id == dep.source_service_id, Service.organization_id == org_id).first()
        if linked and linked.id != target.id:
            return linked
    return None


def evaluate_recovery_preconditions(db: Session, org_id: str, target: Service) -> dict:
    """Assess primary/linked-standby health, replication, target backup freshness, identity, and policy gates."""
    services = db.query(Service).filter(Service.organization_id == org_id).all()
    policy = (
        db.query(RecoveryPolicy)
        .filter(RecoveryPolicy.organization_id == org_id, RecoveryPolicy.enabled.is_(True))
        .first()
    )
    linked_standby = _find_linked_standby(db, org_id, target)
    identity_svc = next((s for s in services if s.kind == "identity"), None)
    latest_backup = (
        db.query(BackupRecord)
        .filter(
            BackupRecord.organization_id == org_id,
            BackupRecord.service_id == target.id,
            BackupRecord.verified.is_(True),
        )
        .order_by(BackupRecord.created_at.desc())
        .first()
    )

    max_lag = policy.max_replication_lag_sec if policy else 30.0
    max_backup_hrs = policy.max_backup_age_hours if policy else 24.0
    backup_fresh = False
    if latest_backup:
        ts = latest_backup.created_at if latest_backup.created_at.tzinfo else latest_backup.created_at.replace(tzinfo=timezone.utc)
        age_hrs = (utc_now() - ts).total_seconds() / 3600.0
        backup_fresh = age_hrs <= max_backup_hrs

    checks = {
        "target_requires_recovery": target.status in ("down", "degraded"),
        "standby_capacity_ready": bool(linked_standby and linked_standby.status in ("standby", "healthy")),
        "replication_lag_within_policy": target.replication_lag_sec <= max_lag,
        "backup_verified_and_fresh": backup_fresh,
        "identity_dependency_healthy": identity_svc is None or identity_svc.status != "down" or target.id == identity_svc.id,
        "external_provider_actions_disabled": target.is_simulated,
    }

    blockers = []
    if not checks["target_requires_recovery"]:
        blockers.append(f"Target service '{target.slug}' is currently '{target.status}' (not unhealthy).")
    if not checks["standby_capacity_ready"]:
        blockers.append(f"No healthy standby recovery target is linked to '{target.slug}'.")
    if not checks["replication_lag_within_policy"]:
        blockers.append(f"Replication lag ({target.replication_lag_sec}s) exceeds policy limit ({max_lag}s).")
    if not checks["backup_verified_and_fresh"]:
        blockers.append(f"No verified backup snapshot for '{target.slug}' within {max_backup_hrs}h policy window.")
    if not checks["identity_dependency_healthy"]:
        blockers.append("Identity provider dependency is currently unavailable.")

    # Backup freshness is strictly part of the safety gate
    safe = all(
        checks[k]
        for k in (
            "target_requires_recovery",
            "standby_capacity_ready",
            "replication_lag_within_policy",
            "backup_verified_and_fresh",
            "identity_dependency_healthy",
        )
    )

    recommendation = (
        f"Safe for two-person approval-gated {('failover' if target.status == 'down' else 'traffic_shift')} to linked standby '{linked_standby.slug}'."
        if safe and linked_standby
        else f"Unsafe for recovery execution: {'; '.join(blockers)}"
    )

    return {
        "checks": checks,
        "linked_standby_slug": linked_standby.slug if linked_standby else None,
        "safe_for_execution": safe,
        "approval_required": policy.approval_required if policy else True,
        "auto_failover_allowed": policy.auto_failover_allowed if policy else False,
        "blockers": blockers,
        "recommendation": recommendation,
        "disclaimer": "Local-only recovery orchestration. Real multi-cloud failover requires live provider testing and RTO/RPO sign-off.",
    }


def _issue_fencing_token(target: Service) -> str:
    target.fencing_epoch += 1
    token = f"fence-{target.fencing_epoch}-{uuid.uuid4().hex[:12]}"
    target.fencing_token = token
    return token


async def _verify_provider_health(db: Session, target: Service) -> tuple[str, float | None, str, str]:
    """Read actual post-recovery health from the provider/monitor instead of trusting self-set values."""
    check = (
        db.query(MonitorCheck)
        .filter(
            MonitorCheck.organization_id == target.organization_id,
            MonitorCheck.service_id == target.id,
            MonitorCheck.enabled.is_(True),
        )
        .first()
    )
    if check:
        status, latency_ms, msg = await execute_probe(check.check_type, check.target, db)
        if status == "healthy" and latency_ms is not None and latency_ms > check.latency_threshold_ms:
            status = "degraded"
            msg = f"{msg} (exceeded threshold {check.latency_threshold_ms}ms)"
        check.last_status = status
        check.last_latency_ms = latency_ms
        check.last_message = msg
        check.last_checked_at = utc_now()
        if target.is_simulated:
            label = "verified_simulated" if status == "healthy" else "verification_failed"
            return status, latency_ms, label, f"[SIMULATED] {msg}"
        return status, latency_ms, ("verified_live" if status == "healthy" else "verification_failed"), msg

    if target.provider == "local-docker":
        meta = json.loads(target.metadata_json or "{}")
        cid = meta.get("container_id") or target.slug.removeprefix("docker-")
        try:
            proc = subprocess.run(
                ["docker", "inspect", "-f", "{{.State.Running}}", cid],
                capture_output=True,
                text=True,
                timeout=3,
                check=False,
            )
            running = proc.returncode == 0 and proc.stdout.strip().lower() == "true"
            if running:
                return "healthy", 1.0, "verified_live", f"Docker container {cid} verified running"
            return "down", None, "verification_failed", f"Docker container {cid} not running ({proc.stderr.strip() or proc.stdout.strip()})"
        except Exception as exc:
            return "down", None, "verification_failed", f"Docker inspect failed: {exc}"

    # Simulated provider state read independently via simulated_provider_healthy flag
    # Always labeled verified_simulated (never verified_live)
    if target.simulated_provider_healthy:
        return "healthy", 48.0, "verified_simulated", "Simulated provider confirmed healthy state (local demo only)"
    return "down", None, "verification_failed", "Simulated provider still reports unhealthy state"


def assess_recovery(
    db: Session,
    *,
    org_id: str,
    service_identifier: str,
    actor: str,
    incident_id: str | None = None,
) -> dict:
    """Create a read-only recovery readiness assessment run."""
    target = _find_service(db, org_id, service_identifier)
    assessment = evaluate_recovery_preconditions(db, org_id, target)
    token = f"assess-{uuid.uuid4().hex[:12]}"
    run = RecoveryRun(
        organization_id=org_id,
        service_id=target.id,
        incident_id=incident_id,
        mode="assess",
        status="assessment_only",
        idempotency_key=str(uuid.uuid4()),
        fencing_token=token,
        requested_by=actor,
        checks_json=json.dumps(assessment["checks"]),
        steps_json=json.dumps(["Evaluated linked standby readiness, replication lag, target backup freshness, and identity dependencies"]),
        verification_status="assessment_only",
    )
    db.add(run)
    db.flush()
    write_audit(
        db,
        organization_id=org_id,
        actor=actor,
        action="recovery.assessed",
        resource_type="recovery_run",
        resource_id=run.id,
        details={"service": target.slug, "safe": assessment["safe_for_execution"]},
    )
    return {
        "run_id": run.id,
        "service_id": target.id,
        "service_slug": target.slug,
        "mode": "assess",
        "status": "assessment_only",
        "fencing_token": token,
        "safe_for_local_simulation": assessment["safe_for_execution"],
        **assessment,
    }


def request_recovery_run(
    db: Session,
    *,
    org_id: str,
    service_identifier: str,
    mode: str,
    actor: str,
    actor_user_id: str | None,
    incident_id: str | None = None,
    idempotency_key: str | None = None,
) -> dict:
    """Step 1 of recovery workflow: open a fenced recovery request awaiting separate approver."""
    target = _find_service(db, org_id, service_identifier)
    idem_key = idempotency_key or str(uuid.uuid4())
    existing = (
        db.query(RecoveryRun)
        .filter(RecoveryRun.organization_id == org_id, RecoveryRun.idempotency_key == idem_key)
        .first()
    )
    if existing and idempotency_key:
        return serialize_recovery_run(existing, target.slug, is_simulated=target.is_simulated, idempotent_replay=True)

    assessment = evaluate_recovery_preconditions(db, org_id, target)
    if not assessment["safe_for_execution"] and mode != "isolate":
        raise HTTPException(status_code=409, detail=f"Recovery safety checks failed: {'; '.join(assessment['blockers'])}")

    fencing_token = _issue_fencing_token(target)
    auto_approved = (not assessment["approval_required"]) and assessment["auto_failover_allowed"] and assessment["safe_for_execution"]
    status = "approved" if auto_approved else "pending_approval"

    run = RecoveryRun(
        organization_id=org_id,
        service_id=target.id,
        incident_id=incident_id,
        mode=mode,
        status=status,
        idempotency_key=idem_key,
        fencing_token=fencing_token,
        requested_by=actor,
        requested_by_user_id=actor_user_id,
        approved_by="policy:auto-failover" if auto_approved else None,
        checks_json=json.dumps(assessment["checks"]),
        steps_json=json.dumps([f"Issued monotonic fencing token {fencing_token}", f"Status: {status}"]),
        verification_status="pending",
    )
    db.add(run)
    db.flush()
    write_audit(
        db,
        organization_id=org_id,
        actor=actor,
        action="recovery.requested",
        resource_type="recovery_run",
        resource_id=run.id,
        details={"service": target.slug, "mode": mode, "fencing_token": fencing_token, "status": status},
    )
    return serialize_recovery_run(run, target.slug, is_simulated=target.is_simulated)


def approve_recovery_run(
    db: Session,
    *,
    org_id: str,
    run_id: str,
    actor: str,
    actor_user_id: str | None,
) -> dict:
    """Step 2: Approve a pending recovery request, strictly forbidding self-approval."""
    run = db.query(RecoveryRun).filter(RecoveryRun.id == run_id, RecoveryRun.organization_id == org_id).first()
    if not run:
        raise HTTPException(status_code=404, detail="Recovery run not found")
    if run.status != "pending_approval":
        raise HTTPException(status_code=409, detail=f"Recovery run cannot be approved from status '{run.status}'")

    same_user_id = bool(actor_user_id and run.requested_by_user_id and actor_user_id == run.requested_by_user_id)
    same_email = actor.strip().lower() == (run.requested_by or "").strip().lower()
    if same_user_id or same_email:
        raise HTTPException(
            status_code=403,
            detail="Self-approval is forbidden: approver must be a different user from requester",
        )

    run.approved_by = actor
    run.approved_by_user_id = actor_user_id
    run.status = "approved"
    steps = json.loads(run.steps_json or "[]")
    steps.append(f"Approved by separate operator {actor}")
    run.steps_json = json.dumps(steps)
    db.flush()

    svc = db.query(Service).filter(Service.id == run.service_id).first()
    write_audit(
        db,
        organization_id=org_id,
        actor=actor,
        action="recovery.approved",
        resource_type="recovery_run",
        resource_id=run.id,
        details={"requested_by": run.requested_by, "approved_by": actor},
    )
    return serialize_recovery_run(run, svc.slug if svc else None, is_simulated=svc.is_simulated if svc else True)


async def execute_approved_recovery_run(
    db: Session,
    *,
    org_id: str,
    run_id: str,
    actor: str,
) -> dict:
    """Step 3: Enforce fencing token, snapshot pre-recovery state, execute, and read live/provider verification."""
    run = db.query(RecoveryRun).filter(RecoveryRun.id == run_id, RecoveryRun.organization_id == org_id).first()
    if not run:
        raise HTTPException(status_code=404, detail="Recovery run not found")

    target = db.query(Service).filter(Service.id == run.service_id, Service.organization_id == org_id).first()
    if not target:
        raise HTTPException(status_code=404, detail="Target service not found")

    if run.status in ("failover_completed", "local_simulation_completed", "failback_completed", "traffic_shift_completed", "isolate_completed"):
        return serialize_recovery_run(run, target.slug, is_simulated=target.is_simulated, idempotent_replay=True)

    if run.status != "approved":
        raise HTTPException(status_code=409, detail=f"Recovery run must be approved before execution (current status: '{run.status}')")

    # Enforce monotonic fencing token match against target service
    if not target.fencing_token or run.fencing_token != target.fencing_token:
        run.status = "aborted_stale_fencing_token"
        run.verification_status = "aborted"
        steps = json.loads(run.steps_json or "[]")
        steps.append(f"Aborted: stale fencing token {run.fencing_token} != current {target.fencing_token}")
        run.steps_json = json.dumps(steps)
        run.completed_at = utc_now()
        write_audit(
            db,
            organization_id=org_id,
            actor=actor,
            action="recovery.aborted_stale_token",
            resource_type="recovery_run",
            resource_id=run.id,
            details={"run_token": run.fencing_token, "current_token": target.fencing_token},
            emit_event=False,
        )
        db.commit()
        raise HTTPException(
            status_code=409,
            detail=f"Fencing token mismatch (stale token '{run.fencing_token}'); run aborted to prevent split-brain",
        )

    assessment = evaluate_recovery_preconditions(db, org_id, target)
    if not assessment["safe_for_execution"] and run.mode != "isolate":
        raise HTTPException(status_code=409, detail=f"Recovery preconditions changed and failed: {'; '.join(assessment['blockers'])}")

    inc = (
        db.query(Incident).filter(Incident.id == run.incident_id, Incident.organization_id == org_id).first()
        if run.incident_id
        else None
    )
    pre_snapshot = {
        "status": target.status,
        "latency_ms": target.latency_ms,
        "error_rate_pct": target.error_rate_pct,
        "availability_pct": target.availability_pct,
        "incident_id": inc.id if inc else None,
        "incident_status": inc.status if inc else None,
    }
    run.pre_recovery_state_json = json.dumps(pre_snapshot)

    now = utc_now()
    steps = json.loads(run.steps_json or "[]")
    steps.append(f"Verified fencing token {run.fencing_token} and captured pre-recovery state snapshot")

    if run.mode == "isolate":
        target.status = "degraded"
        target.latency_ms = 0.0
        target.updated_at = now
        steps.append(f"Isolated service {target.slug} from ingress traffic")
        final_verify = "verified_isolated"
        run.status = "isolate_completed"
    else:
        obs_status, obs_latency, verify_label, verify_msg = await _verify_provider_health(db, target)
        target.status = obs_status
        target.latency_ms = obs_latency
        if obs_status == "healthy":
            target.error_rate_pct = 0.0
            target.availability_pct = 99.95
            final_verify = verify_label
            run.status = "local_simulation_completed" if run.mode == "execute_local_simulation" else f"{run.mode}_completed"
            steps.append(f"Post-recovery health verified from provider: {verify_msg}")
            if inc and inc.status not in ("resolved", "closed"):
                inc.status = "resolved"
                inc.resolved_at = now
                inc.resolution_notes = f"Resolved via {run.mode} ({verify_label}, fencing={run.fencing_token})"
                db.add(
                    IncidentEvent(
                        incident_id=inc.id,
                        actor=actor,
                        event_type="status:resolved",
                        message=inc.resolution_notes,
                    )
                )
        else:
            final_verify = "verification_failed"
            run.status = "failed_verification"
            steps.append(f"Post-recovery verification FAILED ({obs_status}): {verify_msg}")
            if inc:
                db.add(
                    IncidentEvent(
                        incident_id=inc.id,
                        actor=actor,
                        event_type="recovery_verification_failed",
                        message=f"Recovery run {run.id} verification failed: {verify_msg}",
                    )
                )
        target.updated_at = now

    db.add(
        MetricSample(
            organization_id=org_id,
            service_id=target.id,
            status=target.status,
            latency_ms=target.latency_ms,
            error_rate_pct=target.error_rate_pct,
            source=f"recovery:{run.mode}",
            observed_at=now,
        )
    )
    run.verification_status = final_verify
    run.steps_json = json.dumps(steps)
    run.completed_at = now
    db.flush()

    write_audit(
        db,
        organization_id=org_id,
        actor=actor,
        action=f"recovery.{run.status}",
        resource_type="recovery_run",
        resource_id=run.id,
        details={"service": target.slug, "fencing_token": run.fencing_token, "verification_status": final_verify},
    )
    return serialize_recovery_run(run, target.slug, is_simulated=target.is_simulated)


def rollback_recovery_run(
    db: Session,
    *,
    org_id: str,
    service_identifier: str | None,
    run_id: str | None,
    actor: str,
    reason: str = "Operator rollback requested",
) -> dict:
    """Restore target service and linked incident strictly from the pre-recovery state snapshot."""
    if run_id:
        source_run = db.query(RecoveryRun).filter(RecoveryRun.id == run_id, RecoveryRun.organization_id == org_id).first()
        if not source_run:
            raise HTTPException(status_code=404, detail="Recovery run to roll back not found")
        target = db.query(Service).filter(Service.id == source_run.service_id, Service.organization_id == org_id).first()
    else:
        if not service_identifier:
            raise HTTPException(status_code=400, detail="Provide run_id or service_id for rollback")
        target = _find_service(db, org_id, service_identifier)
        source_run = (
            db.query(RecoveryRun)
            .filter(
                RecoveryRun.organization_id == org_id,
                RecoveryRun.service_id == target.id,
                RecoveryRun.pre_recovery_state_json != "{}",
            )
            .order_by(RecoveryRun.created_at.desc())
            .first()
        )

    if not target:
        raise HTTPException(status_code=404, detail="Target service not found")
    if not source_run or source_run.pre_recovery_state_json in ("", "{}"):
        raise HTTPException(status_code=409, detail="No pre-recovery state snapshot exists to roll back")

    snapshot = json.loads(source_run.pre_recovery_state_json)
    now = utc_now()
    target.status = snapshot["status"]
    target.latency_ms = snapshot.get("latency_ms")
    target.error_rate_pct = snapshot.get("error_rate_pct", target.error_rate_pct)
    target.availability_pct = snapshot.get("availability_pct", target.availability_pct)
    target.updated_at = now

    reopened_inc_id = snapshot.get("incident_id")
    prev_inc_status = snapshot.get("incident_status")
    if reopened_inc_id and prev_inc_status:
        inc = db.query(Incident).filter(Incident.id == reopened_inc_id, Incident.organization_id == org_id).first()
        if inc:
            inc.status = prev_inc_status
            if prev_inc_status in ("open", "acknowledged", "investigating"):
                inc.resolved_at = None
            db.add(
                IncidentEvent(
                    incident_id=inc.id,
                    actor=actor,
                    event_type="rollback",
                    message=f"Rolled back run {source_run.id} to snapshot state ({target.status}): {reason}",
                )
            )

    fencing_token = _issue_fencing_token(target)
    steps = [
        f"Issued fencing token {fencing_token}",
        f"Restored service '{target.slug}' from run {source_run.id} pre-recovery snapshot (status={target.status}, latency={target.latency_ms})",
    ]
    rb_run = RecoveryRun(
        organization_id=org_id,
        service_id=target.id,
        incident_id=reopened_inc_id,
        mode="rollback",
        status="rolled_back",
        idempotency_key=str(uuid.uuid4()),
        fencing_token=fencing_token,
        requested_by=actor,
        approved_by=actor,
        checks_json=source_run.checks_json,
        steps_json=json.dumps(steps),
        pre_recovery_state_json=source_run.pre_recovery_state_json,
        rolled_back_from_run_id=source_run.id,
        verification_status="rolled_back",
        completed_at=now,
    )
    db.add(rb_run)
    db.flush()
    write_audit(
        db,
        organization_id=org_id,
        actor=actor,
        action="recovery.rolled_back",
        resource_type="recovery_run",
        resource_id=rb_run.id,
        details={"service": target.slug, "rolled_back_from": source_run.id, "restored_status": target.status},
    )
    return serialize_recovery_run(rb_run, target.slug, is_simulated=target.is_simulated)


async def execute_recovery_workflow(
    db: Session,
    *,
    org_id: str,
    service_identifier: str,
    mode: str,
    actor: str,
    actor_user_id: str | None = None,
    approval: bool = False,
    approved_run_id: str | None = None,
    incident_id: str | None = None,
    idempotency_key: str | None = None,
) -> dict:
    """Unified recovery dispatcher enforcing two-person approval, fencing, verification, and snapshot rollback."""
    if mode == "assess":
        return assess_recovery(db, org_id=org_id, service_identifier=service_identifier, actor=actor, incident_id=incident_id)
    if mode == "rollback":
        return rollback_recovery_run(
            db,
            org_id=org_id,
            service_identifier=service_identifier,
            run_id=approved_run_id,
            actor=actor,
        )
    if mode == "request":
        return request_recovery_run(
            db,
            org_id=org_id,
            service_identifier=service_identifier,
            mode="failover",
            actor=actor,
            actor_user_id=actor_user_id,
            incident_id=incident_id,
            idempotency_key=idempotency_key,
        )
    if approved_run_id:
        return await execute_approved_recovery_run(db, org_id=org_id, run_id=approved_run_id, actor=actor)

    target = _find_service(db, org_id, service_identifier)
    assessment = evaluate_recovery_preconditions(db, org_id, target)
    if assessment["approval_required"]:
        if approval:
            raise HTTPException(
                status_code=403,
                detail="Self-approval is forbidden: create a recovery request and have a different operator approve it",
            )
        raise HTTPException(
            status_code=400,
            detail="Two-person approval required: create a recovery request, have a second operator approve it, then execute",
        )

    # Only reachable when policy explicitly sets approval_required=False and auto_failover_allowed=True
    run_dict = request_recovery_run(
        db,
        org_id=org_id,
        service_identifier=service_identifier,
        mode=mode,
        actor=actor,
        actor_user_id=actor_user_id,
        incident_id=incident_id,
        idempotency_key=idempotency_key,
    )
    return await execute_approved_recovery_run(db, org_id=org_id, run_id=run_dict["run_id"], actor=actor)


def serialize_recovery_run(
    run: RecoveryRun,
    service_slug: str | None,
    *,
    is_simulated: bool = True,
    idempotent_replay: bool = False,
) -> dict:
    return {
        "id": run.id,
        "run_id": run.id,
        "idempotent_replay": idempotent_replay,
        "service_id": run.service_id,
        "service_slug": service_slug,
        "is_simulated": is_simulated,
        "incident_id": run.incident_id,
        "mode": run.mode,
        "status": run.status,
        "fencing_token": run.fencing_token,
        "requested_by": run.requested_by,
        "approved_by": run.approved_by,
        "checks": json.loads(run.checks_json or "{}"),
        "steps": json.loads(run.steps_json or "[]"),
        "pre_recovery_state": json.loads(run.pre_recovery_state_json or "{}"),
        "rolled_back_from_run_id": run.rolled_back_from_run_id,
        "verification_status": run.verification_status,
        "created_at": run.created_at.isoformat(),
        "completed_at": run.completed_at.isoformat() if run.completed_at else None,
    }
