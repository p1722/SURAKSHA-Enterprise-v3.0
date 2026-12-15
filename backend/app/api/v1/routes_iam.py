"""IAM, authentication, organization, user management, and API key routes."""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from backend.app.api.deps import Principal, get_current_principal, require_permission
from backend.app.api.v1.schemas import (
    ApiKeyCreateRequest,
    LoginRequest,
    MfaChallengeVerifyRequest,
    MfaCodeRequest,
    OrgUserCreateRequest,
    OrgUserRoleUpdateRequest,
    PasswordResetConfirmRequest,
    PasswordResetRequest,
    RefreshRequest,
    RegisterOrgRequest,
    SsoCallbackRequest,
    SsoConfigUpdateRequest,
)
from backend.app.core.security import ROLE_PERMISSIONS
from backend.app.db.base import get_db
from backend.app.db.models import ApiKey, Organization, SsoConfiguration, User
from backend.app.services.audit import write_audit
from backend.app.services.iam import (
    build_oidc_authorize_url,
    complete_oidc_callback,
    confirm_password_reset,
    create_org_api_key,
    create_org_user,
    disable_mfa_for_user,
    enable_mfa_for_user,
    login_user,
    logout_session,
    register_organization,
    request_password_reset,
    rotate_refresh_token,
    serialize_sso_config,
    setup_mfa_for_user,
    upsert_sso_config,
    verify_mfa_challenge,
)

router = APIRouter(tags=["IAM & Tenants"])


@router.post("/auth/register", status_code=201)
def register(req: RegisterOrgRequest, db: Session = Depends(get_db)):
    return register_organization(
        db,
        organization_name=req.organization_name,
        full_name=req.full_name,
        email=req.email,
        password=req.password,
        seed_demo=req.seed_demo,
    )


@router.post("/auth/login")
def login(req: LoginRequest, db: Session = Depends(get_db)):
    return login_user(db, email=req.email, password=req.password, totp_code=req.totp_code)


@router.post("/auth/mfa/verify")
def mfa_verify_login(req: MfaChallengeVerifyRequest, db: Session = Depends(get_db)):
    return verify_mfa_challenge(db, challenge_token=req.mfa_challenge_token, code=req.code)


@router.post("/auth/mfa/setup")
def mfa_setup(principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)):
    if not principal.user_id:
        raise HTTPException(status_code=400, detail="MFA setup requires an authenticated user account")
    return setup_mfa_for_user(db, user_id=principal.user_id)


@router.post("/auth/mfa/enable")
def mfa_enable(req: MfaCodeRequest, principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)):
    if not principal.user_id:
        raise HTTPException(status_code=400, detail="MFA requires an authenticated user account")
    return enable_mfa_for_user(db, user_id=principal.user_id, code=req.code)


@router.post("/auth/mfa/disable")
def mfa_disable(req: MfaCodeRequest, principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)):
    if not principal.user_id:
        raise HTTPException(status_code=400, detail="MFA requires an authenticated user account")
    return disable_mfa_for_user(db, user_id=principal.user_id, code=req.code)


@router.get("/auth/sso/config")
def get_sso_config(
    principal: Principal = Depends(require_permission("iam:manage")),
    db: Session = Depends(get_db),
):
    cfg = db.query(SsoConfiguration).filter(SsoConfiguration.organization_id == principal.organization_id).first()
    return serialize_sso_config(cfg) if cfg else {"enabled": False, "configured": False}


@router.put("/auth/sso/config")
def put_sso_config(
    req: SsoConfigUpdateRequest,
    principal: Principal = Depends(require_permission("iam:manage")),
    db: Session = Depends(get_db),
):
    return upsert_sso_config(
        db,
        org_id=principal.organization_id,
        actor=principal.email,
        provider_name=req.provider_name,
        issuer_url=req.issuer_url,
        client_id=req.client_id,
        jwks_uri=req.jwks_uri,
        authorization_endpoint=req.authorization_endpoint,
        default_role=req.default_role,
        enabled=req.enabled,
    )


@router.get("/auth/sso/authorize")
def sso_authorize(
    org_slug: str = Query(min_length=2),
    redirect_uri: str = Query(min_length=8),
    db: Session = Depends(get_db),
):
    return build_oidc_authorize_url(db, org_slug=org_slug, redirect_uri=redirect_uri)


@router.post("/auth/sso/callback")
def sso_callback(req: SsoCallbackRequest, db: Session = Depends(get_db)):
    return complete_oidc_callback(db, organization_slug=req.organization_slug, id_token=req.id_token, state=req.state)


@router.post("/auth/refresh")
def refresh(req: RefreshRequest, db: Session = Depends(get_db)):
    return rotate_refresh_token(db, req.refresh_token)


@router.post("/auth/logout")
def logout(
    req: RefreshRequest,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
):
    logout_session(db, req.refresh_token, actor=principal.email, org_id=principal.organization_id)
    return {"status": "logged_out"}


@router.post("/auth/password-reset/request")
def password_reset_request(req: PasswordResetRequest, db: Session = Depends(get_db)):
    import os
    from backend.app.core.config import get_settings

    raw_token = request_password_reset(db, req.email)
    settings = get_settings()
    env_mode = (os.getenv("SURAKSHA_ENV") or settings.environment).lower()
    expose_test_token = os.getenv("SURAKSHA_EXPOSE_DEV_RESET_TOKEN", "").lower() == "true"
    resp = {
        "status": "accepted",
        "message": "If the email exists, a single-use reset token has been generated.",
    }
    if env_mode != "production" and expose_test_token and raw_token:
        resp["dev_reset_token"] = raw_token
    return resp


@router.post("/auth/password-reset/confirm")
def password_reset_confirm(req: PasswordResetConfirmRequest, db: Session = Depends(get_db)):
    confirm_password_reset(db, req.token, req.new_password)
    return {"status": "password_updated"}


@router.get("/auth/me")
def me(principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)):
    org = db.query(Organization).filter(Organization.id == principal.organization_id).first()
    user = db.query(User).filter(User.id == principal.user_id).first() if principal.user_id else None
    return {
        "user_id": principal.user_id,
        "email": principal.email,
        "role": principal.role,
        "mfa_enabled": user.mfa_enabled if user else False,
        "permissions": sorted(ROLE_PERMISSIONS.get(principal.role, set())),
        "auth_method": principal.auth_method,
        "organization": {"id": org.id, "name": org.name, "slug": org.slug, "tier": org.tier} if org else None,
    }


@router.get("/organizations/current")
def current_org(
    principal: Principal = Depends(require_permission("org:read")),
    db: Session = Depends(get_db),
):
    org = db.query(Organization).filter(Organization.id == principal.organization_id).first()
    if not org:
        raise HTTPException(status_code=404, detail="Organization not found")
    return {
        "id": org.id,
        "name": org.name,
        "slug": org.slug,
        "tier": org.tier,
        "is_active": org.is_active,
        "created_at": org.created_at.isoformat(),
    }


@router.get("/iam/users")
def list_users(
    principal: Principal = Depends(require_permission("iam:manage")),
    db: Session = Depends(get_db),
):
    users = (
        db.query(User)
        .filter(User.organization_id == principal.organization_id)
        .order_by(User.created_at.asc())
        .all()
    )
    return [
        {
            "id": u.id,
            "email": u.email,
            "full_name": u.full_name,
            "role": u.role,
            "is_active": u.is_active,
            "mfa_enabled": u.mfa_enabled,
            "last_login_at": u.last_login_at.isoformat() if u.last_login_at else None,
            "created_at": u.created_at.isoformat(),
        }
        for u in users
    ]


@router.post("/iam/users", status_code=201)
def add_user(
    req: OrgUserCreateRequest,
    principal: Principal = Depends(require_permission("iam:manage")),
    db: Session = Depends(get_db),
):
    return create_org_user(
        db,
        org_id=principal.organization_id,
        actor=principal.email,
        email=req.email,
        full_name=req.full_name,
        password=req.password,
        role=req.role,
    )


@router.patch("/iam/users/{user_id}/role")
def update_user_role(
    user_id: str,
    req: OrgUserRoleUpdateRequest,
    principal: Principal = Depends(require_permission("iam:manage")),
    db: Session = Depends(get_db),
):
    user = (
        db.query(User)
        .filter(User.id == user_id, User.organization_id == principal.organization_id)
        .first()
    )
    if not user:
        raise HTTPException(status_code=404, detail="User not found in organization")
    user.role = req.role
    if req.is_active is not None:
        user.is_active = req.is_active
    db.flush()
    write_audit(
        db,
        organization_id=principal.organization_id,
        actor=principal.email,
        action="iam.user_role_updated",
        resource_type="user",
        resource_id=user.id,
        details={"role": user.role, "is_active": user.is_active},
    )
    return {"id": user.id, "email": user.email, "role": user.role, "is_active": user.is_active}


@router.get("/iam/api-keys")
def list_api_keys(
    principal: Principal = Depends(require_permission("iam:manage")),
    db: Session = Depends(get_db),
):
    keys = (
        db.query(ApiKey)
        .filter(ApiKey.organization_id == principal.organization_id)
        .order_by(ApiKey.created_at.desc())
        .all()
    )
    return [
        {
            "id": k.id,
            "name": k.name,
            "key_prefix": k.key_prefix,
            "role": k.role,
            "is_active": k.is_active,
            "last_used_at": k.last_used_at.isoformat() if k.last_used_at else None,
            "created_at": k.created_at.isoformat(),
        }
        for k in keys
    ]


@router.post("/iam/api-keys", status_code=201)
def create_api_key_route(
    req: ApiKeyCreateRequest,
    principal: Principal = Depends(require_permission("iam:manage")),
    db: Session = Depends(get_db),
):
    if not principal.user_id:
        raise HTTPException(status_code=400, detail="API keys must be created by an authenticated user")
    return create_org_api_key(
        db,
        org_id=principal.organization_id,
        user_id=principal.user_id,
        actor=principal.email,
        name=req.name,
        role=req.role,
    )


@router.delete("/iam/api-keys/{key_id}")
def revoke_api_key(
    key_id: str,
    principal: Principal = Depends(require_permission("iam:manage")),
    db: Session = Depends(get_db),
):
    key = (
        db.query(ApiKey)
        .filter(ApiKey.id == key_id, ApiKey.organization_id == principal.organization_id)
        .first()
    )
    if not key:
        raise HTTPException(status_code=404, detail="API key not found")
    key.is_active = False
    write_audit(
        db,
        organization_id=principal.organization_id,
        actor=principal.email,
        action="iam.api_key_revoked",
        resource_type="api_key",
        resource_id=key.id,
        details={"prefix": key.key_prefix},
    )
    return {"status": "revoked", "id": key.id}
