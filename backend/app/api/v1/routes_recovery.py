"""Recovery policies, two-person approval requests, fenced execution, live verification, and snapshot rollback routes."""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from backend.app.api.deps import Principal, get_current_principal, require_permission
from backend.app.api.v1.schemas import (
    PolicyUpdateRequest,
    RecoveryRequest,
    RecoveryRollbackRequest,
    RecoveryRunCreateRequest,
)
from backend.app.core.security import has_permission
from backend.app.db.base import get_db
from backend.app.db.models import RecoveryPolicy, RecoveryRun, Service
from backend.app.services.audit import write_audit
from backend.app.services.recovery import (
    approve_recovery_run,
    execute_approved_recovery_run,
    execute_recovery_workflow,
    request_recovery_run,
    rollback_recovery_run,
    serialize_recovery_run,
)

router = APIRouter()


@router.get("/policies", tags=["Recovery"])
def list_policies(
    principal: Principal = Depends(require_permission("recovery:assess")),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(RecoveryPolicy)
        .filter(RecoveryPolicy.organization_id == principal.organization_id)
        .order_by(RecoveryPolicy.created_at.asc())
        .all()
    )
    return [
        {
            "id": p.id,
            "name": p.name,
            "description": p.description,
            "enabled": p.enabled,
            "approval_required": p.approval_required,
            "auto_failover_allowed": p.auto_failover_allowed,
            "max_replication_lag_sec": p.max_replication_lag_sec,
            "max_backup_age_hours": p.max_backup_age_hours,
        }
        for p in rows
    ]


@router.patch("/policies/{policy_id}", tags=["Recovery"])
def update_policy(
    policy_id: str,
    req: PolicyUpdateRequest,
    principal: Principal = Depends(require_permission("recovery:approve")),
    db: Session = Depends(get_db),
):
    policy = (
        db.query(RecoveryPolicy)
        .filter(RecoveryPolicy.id == policy_id, RecoveryPolicy.organization_id == principal.organization_id)
        .first()
    )
    if not policy:
        raise HTTPException(status_code=404, detail="Policy not found")
    for field in ("enabled", "approval_required", "auto_failover_allowed", "max_replication_lag_sec", "max_backup_age_hours"):
        val = getattr(req, field)
        if val is not None:
            setattr(policy, field, val)
    write_audit(
        db,
        organization_id=principal.organization_id,
        actor=principal.email,
        action="recovery.policy_updated",
        resource_type="recovery_policy",
        resource_id=policy.id,
        details=req.model_dump(exclude_none=True),
    )
    return {
        "id": policy.id,
        "enabled": policy.enabled,
        "approval_required": policy.approval_required,
        "auto_failover_allowed": policy.auto_failover_allowed,
    }


@router.post("/recovery", tags=["Recovery"])
async def recovery_endpoint(
    req: RecoveryRequest,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
):
    needed = "recovery:assess" if req.mode == "assess" else "recovery:execute"
    if not has_permission(principal.role, needed):
        raise HTTPException(status_code=403, detail=f"Forbidden: missing permission '{needed}'")

    return await execute_recovery_workflow(
        db,
        org_id=principal.organization_id,
        service_identifier=req.service_id,
        mode=req.mode,
        actor=principal.email,
        actor_user_id=principal.user_id,
        approval=req.approval,
        approved_run_id=req.approved_run_id,
        incident_id=req.incident_id,
        idempotency_key=req.idempotency_key,
    )


@router.post("/recovery/requests", status_code=201, tags=["Recovery"])
def create_recovery_request(
    req: RecoveryRunCreateRequest,
    principal: Principal = Depends(require_permission("recovery:execute")),
    db: Session = Depends(get_db),
):
    return request_recovery_run(
        db,
        org_id=principal.organization_id,
        service_identifier=req.service_id,
        mode=req.mode,
        actor=principal.email,
        actor_user_id=principal.user_id,
        incident_id=req.incident_id,
        idempotency_key=req.idempotency_key,
    )


@router.post("/recovery/runs/{run_id}/approve", tags=["Recovery"])
def approve_run(
    run_id: str,
    principal: Principal = Depends(require_permission("recovery:approve")),
    db: Session = Depends(get_db),
):
    return approve_recovery_run(
        db,
        org_id=principal.organization_id,
        run_id=run_id,
        actor=principal.email,
        actor_user_id=principal.user_id,
    )


@router.post("/recovery/runs/{run_id}/execute", tags=["Recovery"])
async def execute_run(
    run_id: str,
    principal: Principal = Depends(require_permission("recovery:execute")),
    db: Session = Depends(get_db),
):
    return await execute_approved_recovery_run(
        db,
        org_id=principal.organization_id,
        run_id=run_id,
        actor=principal.email,
    )


@router.post("/recovery/runs/{run_id}/rollback", tags=["Recovery"])
def rollback_run(
    run_id: str,
    req: RecoveryRollbackRequest | None = None,
    principal: Principal = Depends(require_permission("recovery:execute")),
    db: Session = Depends(get_db),
):
    return rollback_recovery_run(
        db,
        org_id=principal.organization_id,
        service_identifier=None,
        run_id=run_id,
        actor=principal.email,
        reason=req.reason if req else "Operator rollback requested",
    )


@router.get("/recovery-runs", tags=["Recovery"])
def list_recovery_runs(
    limit: int = Query(default=50, ge=1, le=200),
    principal: Principal = Depends(require_permission("recovery:assess")),
    db: Session = Depends(get_db),
):
    runs = (
        db.query(RecoveryRun)
        .filter(RecoveryRun.organization_id == principal.organization_id)
        .order_by(RecoveryRun.created_at.desc())
        .limit(limit)
        .all()
    )
    svc_map = {
        s.id: s
        for s in db.query(Service).filter(Service.organization_id == principal.organization_id).all()
    }
    return [
        serialize_recovery_run(
            r,
            svc_map[r.service_id].slug if r.service_id in svc_map else None,
            is_simulated=svc_map[r.service_id].is_simulated if r.service_id in svc_map else True,
        )
        for r in runs
    ]
