"""Authentication, tenant isolation, SSE ticket verification, and RBAC permission dependencies."""

from dataclasses import dataclass
from datetime import datetime, timezone
import os

from fastapi import Depends, Header, HTTPException, Query
from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.core.security import decode_token, has_permission, hash_token, verify_constant_time
from backend.app.db.base import get_db, utc_now
from backend.app.db.models import ApiKey, ConsumedToken, Organization, User
from backend.app.services.seed import seed_organization_baseline


@dataclass(frozen=True)
class Principal:
    """Authenticated caller identity scoped to a single organization."""

    user_id: str | None
    organization_id: str
    email: str
    role: str
    auth_method: str


def _ensure_default_demo_org(db: Session) -> Organization:
    org = db.query(Organization).filter(Organization.slug == "demo-org").first()
    if not org:
        org = Organization(name="SURAKSHA Demo Organization", slug="demo-org", tier="enterprise")
        db.add(org)
        db.flush()
        seed_organization_baseline(db, org.id, include_demo_services=True)
    return org


def _authenticate_credentials(
    *,
    authorization: str | None,
    x_api_key: str | None,
    db: Session,
) -> Principal:
    settings = get_settings()
    bearer = (authorization or "").removeprefix("Bearer ").strip() if authorization else ""

    candidate_key = (x_api_key or "").strip() or (bearer if bearer.startswith("srk_") else "")
    if candidate_key:
        key_rec = (
            db.query(ApiKey)
            .filter(ApiKey.key_hash == hash_token(candidate_key), ApiKey.is_active.is_(True))
            .first()
        )
        if key_rec:
            key_rec.last_used_at = utc_now()
            return Principal(
                user_id=key_rec.created_by,
                organization_id=key_rec.organization_id,
                email=f"apikey:{key_rec.key_prefix}",
                role=key_rec.role,
                auth_method="api_key",
            )
        legacy_key = os.getenv("SURAKSHA_API_KEY") or settings.legacy_api_key
        if legacy_key and verify_constant_time(candidate_key, legacy_key):
            org = _ensure_default_demo_org(db)
            return Principal(
                user_id=None,
                organization_id=org.id,
                email="legacy-api-key",
                role="org_admin",
                auth_method="legacy_api_key",
            )
        raise HTTPException(status_code=401, detail="Invalid API key")

    if bearer:
        try:
            payload = decode_token(bearer, expected_type="access")
        except Exception as exc:
            legacy_key = os.getenv("SURAKSHA_API_KEY") or settings.legacy_api_key
            if legacy_key and verify_constant_time(bearer, legacy_key):
                org = _ensure_default_demo_org(db)
                return Principal(
                    user_id=None,
                    organization_id=org.id,
                    email="legacy-bearer-key",
                    role="org_admin",
                    auth_method="legacy_api_key",
                )
            raise HTTPException(status_code=401, detail="Invalid or expired access token") from exc

        user = (
            db.query(User)
            .filter(User.id == payload["sub"], User.organization_id == payload["org_id"], User.is_active.is_(True))
            .first()
        )
        if not user:
            raise HTTPException(status_code=401, detail="User account inactive or missing")
        return Principal(
            user_id=user.id,
            organization_id=user.organization_id,
            email=user.email,
            role=user.role,
            auth_method="jwt",
        )

    allow_demo = os.getenv("SURAKSHA_ALLOW_ANONYMOUS_DEMO", "").lower() == "true" or settings.allow_anonymous_demo
    if allow_demo and not (os.getenv("SURAKSHA_API_KEY") or settings.legacy_api_key):
        org = _ensure_default_demo_org(db)
        return Principal(
            user_id=None,
            organization_id=org.id,
            email="demo-operator@localhost",
            role="sre_engineer",
            auth_method="anonymous_demo",
        )

    raise HTTPException(status_code=401, detail="Authentication required (Bearer JWT or X-API-Key)")


def get_current_principal(
    authorization: str | None = Header(default=None),
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    db: Session = Depends(get_db),
) -> Principal:
    """Authenticate caller strictly via Authorization header or X-API-Key (never URL query tokens)."""
    return _authenticate_credentials(authorization=authorization, x_api_key=x_api_key, db=db)


def get_sse_principal(
    ticket: str | None = Query(default=None),
    authorization: str | None = Header(default=None),
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    db: Session = Depends(get_db),
) -> Principal:
    """Authenticate SSE stream via header credentials or a 30s single-use SSE ticket."""
    if ticket:
        try:
            payload = decode_token(ticket.strip(), expected_type="sse_ticket")
        except Exception as exc:
            raise HTTPException(status_code=401, detail="Invalid or expired SSE ticket") from exc
        jti = payload.get("jti", "")
        if not jti or db.query(ConsumedToken).filter(ConsumedToken.jti == jti).first():
            raise HTTPException(status_code=401, detail="SSE ticket already consumed")
        db.query(ConsumedToken).filter(ConsumedToken.expires_at < utc_now()).delete()
        db.add(
            ConsumedToken(
                jti=jti,
                token_type="sse_ticket",
                expires_at=datetime.fromtimestamp(payload["exp"], tz=timezone.utc),
            )
        )
        db.commit()
        return Principal(
            user_id=None if payload["sub"] == payload["email"] else payload["sub"],
            organization_id=payload["org_id"],
            email=payload["email"],
            role=payload["role"],
            auth_method="sse_ticket",
        )
    return _authenticate_credentials(authorization=authorization, x_api_key=x_api_key, db=db)


def require_permission(permission: str):
    """Dependency factory enforcing RBAC permission checks."""

    def _check(principal: Principal = Depends(get_current_principal)) -> Principal:
        if not has_permission(principal.role, permission):
            raise HTTPException(status_code=403, detail=f"Forbidden: missing permission '{permission}'")
        return principal

    return _check
