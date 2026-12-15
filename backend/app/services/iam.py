"""Identity, authentication, session rotation, RBAC, and tenant isolation services."""

from datetime import datetime, timedelta, timezone
import re
import secrets
import uuid

from fastapi import HTTPException
from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.core.security import (
    ROLES,
    create_access_token,
    create_mfa_challenge_token,
    create_oidc_state_token,
    create_refresh_token,
    decode_token,
    generate_api_key,
    hash_password,
    hash_token,
    verify_password,
)
from backend.app.core.totp import build_otpauth_uri, generate_totp_secret, verify_totp
from backend.app.db.base import utc_now
from backend.app.db.models import ApiKey, ConsumedToken, Organization, RefreshToken, SsoConfiguration, User
from backend.app.services.audit import write_audit
from backend.app.services.seed import seed_organization_baseline


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug[:60] or f"org-{uuid.uuid4().hex[:8]}"


def _issue_session_tokens(db: Session, user: User, family_id: str | None = None) -> dict:
    fid = family_id or str(uuid.uuid4())
    access = create_access_token(
        user_id=user.id,
        org_id=user.organization_id,
        role=user.role,
        email=user.email,
    )
    refresh, jti, expires_at = create_refresh_token(
        user_id=user.id,
        org_id=user.organization_id,
        family_id=fid,
    )
    db.add(
        RefreshToken(
            id=jti,
            user_id=user.id,
            organization_id=user.organization_id,
            family_id=fid,
            token_hash=hash_token(refresh),
            revoked=False,
            expires_at=expires_at,
        )
    )
    db.flush()
    return {
        "access_token": access,
        "refresh_token": refresh,
        "token_type": "bearer",
        "expires_in_minutes": get_settings().access_token_expire_minutes,
    }


def register_organization(
    db: Session,
    *,
    organization_name: str,
    full_name: str,
    email: str,
    password: str,
    seed_demo: bool = True,
) -> dict:
    """Create a new isolated tenant organization and its initial org_admin user."""
    normalized_email = email.strip().lower()
    if db.query(User).filter(User.email == normalized_email).first():
        raise HTTPException(status_code=409, detail="Email is already registered")

    base_slug = _slugify(organization_name)
    slug = base_slug
    if db.query(Organization).filter(Organization.slug == slug).first():
        slug = f"{base_slug[:48]}-{uuid.uuid4().hex[:6]}"

    org = Organization(name=organization_name.strip(), slug=slug, tier="enterprise")
    db.add(org)
    db.flush()

    user = User(
        organization_id=org.id,
        email=normalized_email,
        full_name=full_name.strip(),
        password_hash=hash_password(password),
        role="org_admin",
        is_active=True,
    )
    db.add(user)
    db.flush()

    seed_organization_baseline(db, org.id, include_demo_services=seed_demo)
    tokens = _issue_session_tokens(db, user)
    write_audit(
        db,
        organization_id=org.id,
        actor=user.email,
        action="iam.organization_registered",
        resource_type="organization",
        resource_id=org.id,
        details={"org_slug": org.slug, "seed_demo": seed_demo},
    )
    return {
        "user": _serialize_user(user),
        "organization": {"id": org.id, "name": org.name, "slug": org.slug, "tier": org.tier},
        **tokens,
    }


def login_user(db: Session, *, email: str, password: str, totp_code: str | None = None) -> dict:
    """Authenticate a user with Argon2id, lockout throttling, and optional TOTP MFA."""
    settings = get_settings()
    normalized_email = email.strip().lower()
    user = db.query(User).filter(User.email == normalized_email).first()
    if not user or not user.is_active:
        raise HTTPException(status_code=401, detail="Invalid email or password")

    now = utc_now()
    locked_until = user.locked_until
    if locked_until and locked_until.tzinfo is None:
        locked_until = locked_until.replace(tzinfo=timezone.utc)
    if locked_until and locked_until > now:
        raise HTTPException(
            status_code=423,
            detail=f"Account temporarily locked until {locked_until.isoformat()} due to failed login attempts",
        )

    if not verify_password(password, user.password_hash):
        user.failed_attempts += 1
        if user.failed_attempts >= settings.lockout_threshold:
            user.locked_until = now + timedelta(minutes=settings.lockout_minutes)
        write_audit(
            db,
            organization_id=user.organization_id,
            actor=normalized_email,
            action="iam.login_failed",
            resource_type="user",
            resource_id=user.id,
            details={"failed_attempts": user.failed_attempts},
            emit_event=False,
        )
        db.commit()
        raise HTTPException(status_code=401, detail="Invalid email or password")

    if user.mfa_enabled and user.mfa_secret:
        if not totp_code:
            challenge = create_mfa_challenge_token(user_id=user.id, org_id=user.organization_id, email=user.email)
            return {
                "mfa_required": True,
                "mfa_challenge_token": challenge,
                "email": user.email,
            }
        if not verify_totp(user.mfa_secret, totp_code):
            user.failed_attempts += 1
            if user.failed_attempts >= settings.lockout_threshold:
                user.locked_until = now + timedelta(minutes=settings.lockout_minutes)
            write_audit(
                db,
                organization_id=user.organization_id,
                actor=user.email,
                action="iam.mfa_failed",
                resource_type="user",
                resource_id=user.id,
                details={"failed_attempts": user.failed_attempts},
                emit_event=False,
            )
            db.commit()
            raise HTTPException(status_code=401, detail="Invalid MFA authenticator code")

    user.failed_attempts = 0
    user.locked_until = None
    user.last_login_at = now
    db.flush()

    org = db.query(Organization).filter(Organization.id == user.organization_id).first()
    tokens = _issue_session_tokens(db, user)
    write_audit(
        db,
        organization_id=user.organization_id,
        actor=user.email,
        action="iam.login_succeeded",
        resource_type="user",
        resource_id=user.id,
        details={"role": user.role, "mfa": user.mfa_enabled},
    )
    return {
        "mfa_required": False,
        "user": _serialize_user(user),
        "organization": {"id": org.id, "name": org.name, "slug": org.slug, "tier": org.tier} if org else None,
        **tokens,
    }


def verify_mfa_challenge(db: Session, *, challenge_token: str, code: str) -> dict:
    """Complete a single-use two-step MFA login using a valid TOTP code."""
    settings = get_settings()
    try:
        payload = decode_token(challenge_token, expected_type="mfa_challenge")
    except Exception as exc:
        raise HTTPException(status_code=401, detail="Invalid or expired MFA challenge token") from exc

    jti = payload.get("jti", "")
    if not jti or db.query(ConsumedToken).filter(ConsumedToken.jti == jti).first():
        raise HTTPException(status_code=401, detail="MFA challenge token already used or invalid")

    user = db.query(User).filter(User.id == payload["sub"], User.is_active.is_(True)).first()
    if not user or not user.mfa_enabled or not user.mfa_secret:
        raise HTTPException(status_code=401, detail="MFA is not enabled for this user")

    now = utc_now()
    locked_until = user.locked_until
    if locked_until and locked_until.tzinfo is None:
        locked_until = locked_until.replace(tzinfo=timezone.utc)
    if locked_until and locked_until > now:
        raise HTTPException(status_code=423, detail=f"Account locked until {locked_until.isoformat()}")

    if not verify_totp(user.mfa_secret, code):
        user.failed_attempts += 1
        if user.failed_attempts >= settings.lockout_threshold:
            user.locked_until = now + timedelta(minutes=settings.lockout_minutes)
        db.commit()
        raise HTTPException(status_code=401, detail="Invalid MFA authenticator code")

    db.add(
        ConsumedToken(
            jti=jti,
            token_type="mfa_challenge",
            expires_at=datetime.fromtimestamp(payload["exp"], tz=timezone.utc),
        )
    )
    user.failed_attempts = 0
    user.locked_until = None
    user.last_login_at = now
    db.flush()
    org = db.query(Organization).filter(Organization.id == user.organization_id).first()
    tokens = _issue_session_tokens(db, user)
    write_audit(
        db,
        organization_id=user.organization_id,
        actor=user.email,
        action="iam.mfa_login_succeeded",
        resource_type="user",
        resource_id=user.id,
    )
    return {
        "mfa_required": False,
        "user": _serialize_user(user),
        "organization": {"id": org.id, "name": org.name, "slug": org.slug, "tier": org.tier} if org else None,
        **tokens,
    }


def setup_mfa_for_user(db: Session, *, user_id: str) -> dict:
    """Provision a new TOTP secret and otpauth URI (refuses if MFA is already active)."""
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if user.mfa_enabled:
        raise HTTPException(status_code=400, detail="Disable active MFA before provisioning a new authenticator secret")
    secret = generate_totp_secret()
    user.mfa_secret = secret
    user.mfa_enabled = False
    db.flush()
    return {
        "secret": secret,
        "otpauth_uri": build_otpauth_uri(secret=secret, email=user.email),
        "mfa_enabled": False,
    }


def enable_mfa_for_user(db: Session, *, user_id: str, code: str) -> dict:
    """Verify initial TOTP code and activate MFA enforcement on user login."""
    user = db.query(User).filter(User.id == user_id).first()
    if not user or not user.mfa_secret:
        raise HTTPException(status_code=400, detail="Run MFA setup first")
    if user.mfa_enabled:
        raise HTTPException(status_code=400, detail="MFA is already enabled")
    if not verify_totp(user.mfa_secret, code):
        raise HTTPException(status_code=400, detail="Invalid 6-digit TOTP verification code")
    user.mfa_enabled = True
    db.flush()
    write_audit(
        db,
        organization_id=user.organization_id,
        actor=user.email,
        action="iam.mfa_enabled",
        resource_type="user",
        resource_id=user.id,
    )
    return {"mfa_enabled": True}


def disable_mfa_for_user(db: Session, *, user_id: str, code: str) -> dict:
    """Disable TOTP MFA after verifying current authenticator code."""
    user = db.query(User).filter(User.id == user_id).first()
    if not user or not user.mfa_enabled or not user.mfa_secret:
        raise HTTPException(status_code=400, detail="MFA is not currently enabled")
    if not verify_totp(user.mfa_secret, code):
        raise HTTPException(status_code=401, detail="Invalid 6-digit TOTP code")
    user.mfa_enabled = False
    user.mfa_secret = None
    db.flush()
    write_audit(
        db,
        organization_id=user.organization_id,
        actor=user.email,
        action="iam.mfa_disabled",
        resource_type="user",
        resource_id=user.id,
    )
    return {"mfa_enabled": False}


def upsert_sso_config(
    db: Session,
    *,
    org_id: str,
    actor: str,
    provider_name: str,
    issuer_url: str,
    client_id: str,
    jwks_uri: str | None,
    authorization_endpoint: str | None,
    default_role: str,
    enabled: bool,
) -> dict:
    """Configure OIDC/SAML enterprise SSO settings for an organization."""
    cfg = db.query(SsoConfiguration).filter(SsoConfiguration.organization_id == org_id).first()
    clean_issuer = issuer_url.rstrip("/")
    auth_ep = authorization_endpoint or f"{clean_issuer}/authorize"
    jwks = jwks_uri or f"{clean_issuer}/.well-known/jwks.json"

    if not cfg:
        cfg = SsoConfiguration(
            organization_id=org_id,
            provider_name=provider_name,
            issuer_url=clean_issuer,
            client_id=client_id.strip(),
            jwks_uri=jwks,
            authorization_endpoint=auth_ep,
            default_role=default_role,
            enabled=enabled,
        )
        db.add(cfg)
    else:
        cfg.provider_name = provider_name
        cfg.issuer_url = clean_issuer
        cfg.client_id = client_id.strip()
        cfg.jwks_uri = jwks
        cfg.authorization_endpoint = auth_ep
        cfg.default_role = default_role
        cfg.enabled = enabled
        cfg.updated_at = utc_now()
    db.flush()
    write_audit(
        db,
        organization_id=org_id,
        actor=actor,
        action="iam.sso_configured",
        resource_type="sso_configuration",
        resource_id=cfg.id,
        details={"provider_name": provider_name, "enabled": enabled, "issuer": clean_issuer},
    )
    return serialize_sso_config(cfg)


def serialize_sso_config(cfg: SsoConfiguration) -> dict:
    return {
        "id": cfg.id,
        "provider_name": cfg.provider_name,
        "issuer_url": cfg.issuer_url,
        "client_id": cfg.client_id,
        "jwks_uri": cfg.jwks_uri,
        "authorization_endpoint": cfg.authorization_endpoint,
        "default_role": cfg.default_role,
        "enabled": cfg.enabled,
        "updated_at": cfg.updated_at.isoformat(),
    }


def build_oidc_authorize_url(db: Session, *, org_slug: str, redirect_uri: str) -> dict:
    """Generate an OIDC authorization redirect URL with signed anti-CSRF state and nonce."""
    from urllib.parse import urlencode

    org = db.query(Organization).filter(Organization.slug == org_slug.strip()).first()
    if not org:
        raise HTTPException(status_code=404, detail="Organization not found")
    cfg = db.query(SsoConfiguration).filter(SsoConfiguration.organization_id == org.id, SsoConfiguration.enabled.is_(True)).first()
    if not cfg:
        raise HTTPException(status_code=400, detail="Enterprise SSO is not configured/enabled for this organization")
    nonce = secrets.token_urlsafe(16)
    state = create_oidc_state_token(org_slug=org.slug, nonce=nonce)
    params = urlencode(
        {
            "client_id": cfg.client_id,
            "response_type": "id_token",
            "scope": "openid email profile",
            "redirect_uri": redirect_uri,
            "state": state,
            "nonce": nonce,
        }
    )
    return {"authorization_url": f"{cfg.authorization_endpoint}?{params}", "state": state, "provider": cfg.provider_name}


def complete_oidc_callback(db: Session, *, organization_slug: str, id_token: str, state: str) -> dict:
    """Verify signed OIDC state, anti-replay jti, JWKS ID token, and email_verified claim."""
    import jwt as pyjwt

    try:
        state_payload = decode_token(state, expected_type="oidc_state")
    except Exception as exc:
        raise HTTPException(status_code=401, detail="Invalid or expired OIDC state parameter") from exc

    if state_payload.get("org_slug") != organization_slug.strip():
        raise HTTPException(status_code=400, detail="OIDC state organization mismatch")

    state_jti = state_payload.get("jti", "")
    if not state_jti or db.query(ConsumedToken).filter(ConsumedToken.jti == state_jti).first():
        raise HTTPException(status_code=401, detail="OIDC state already consumed (replay detected)")

    org = db.query(Organization).filter(Organization.slug == organization_slug.strip()).first()
    if not org:
        raise HTTPException(status_code=404, detail="Organization not found")
    cfg = db.query(SsoConfiguration).filter(SsoConfiguration.organization_id == org.id, SsoConfiguration.enabled.is_(True)).first()
    if not cfg or not cfg.jwks_uri:
        raise HTTPException(status_code=400, detail="Enterprise SSO is not configured/enabled for this organization")

    try:
        jwk_client = pyjwt.PyJWKClient(cfg.jwks_uri)
        signing_key = jwk_client.get_signing_key_from_jwt(id_token)
        claims = pyjwt.decode(
            id_token,
            signing_key.key,
            algorithms=["RS256", "ES256"],
            audience=cfg.client_id,
            issuer=cfg.issuer_url,
        )
    except Exception as exc:
        raise HTTPException(status_code=401, detail=f"OIDC ID token verification failed: {exc}") from exc

    if claims.get("nonce") != state_payload.get("nonce"):
        raise HTTPException(status_code=401, detail="OIDC ID token nonce mismatch")
    if claims.get("email_verified") is not True:
        raise HTTPException(status_code=403, detail="OIDC token email_verified must be true")

    email = str(claims.get("email", "")).strip().lower()
    if not email:
        raise HTTPException(status_code=400, detail="OIDC token missing required 'email' claim")

    db.add(
        ConsumedToken(
            jti=state_jti,
            token_type="oidc_state",
            expires_at=datetime.fromtimestamp(state_payload["exp"], tz=timezone.utc),
        )
    )

    user = db.query(User).filter(User.email == email, User.organization_id == org.id).first()
    if user and not user.is_active:
        raise HTTPException(status_code=401, detail="User account is inactive")
    if not user:
        existing_elsewhere = db.query(User).filter(User.email == email).first()
        if existing_elsewhere:
            raise HTTPException(status_code=409, detail="Email is already registered under another organization")
        user = User(
            organization_id=org.id,
            email=email,
            full_name=str(claims.get("name") or email.split("@")[0]),
            password_hash=hash_password(secrets.token_urlsafe(32)),
            role=cfg.default_role,
            is_active=True,
        )
        db.add(user)
        db.flush()

    tokens = _issue_session_tokens(db, user)
    write_audit(
        db,
        organization_id=org.id,
        actor=user.email,
        action="iam.sso_login_succeeded",
        resource_type="user",
        resource_id=user.id,
        details={"provider": cfg.provider_name},
    )
    return {
        "user": _serialize_user(user),
        "organization": {"id": org.id, "name": org.name, "slug": org.slug, "tier": org.tier},
        **tokens,
    }


def rotate_refresh_token(db: Session, refresh_token: str) -> dict:
    """Validate and rotate a refresh token; revoke token family on reuse."""
    try:
        payload = decode_token(refresh_token, expected_type="refresh")
    except Exception as exc:
        raise HTTPException(status_code=401, detail="Invalid or expired refresh token") from exc

    token_hash = hash_token(refresh_token)
    record = db.query(RefreshToken).filter(RefreshToken.token_hash == token_hash).first()
    if not record:
        raise HTTPException(status_code=401, detail="Refresh token not recognized")

    if record.revoked:
        # Refresh token reuse detected -> revoke entire token family and commit before raising 401
        db.query(RefreshToken).filter(RefreshToken.family_id == record.family_id).update({"revoked": True})
        db.commit()
        raise HTTPException(status_code=401, detail="Refresh token reuse detected; session family revoked")

    expires_at = record.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if expires_at < utc_now():
        raise HTTPException(status_code=401, detail="Refresh token expired")

    user = db.query(User).filter(User.id == record.user_id, User.is_active.is_(True)).first()
    if not user:
        raise HTTPException(status_code=401, detail="User account inactive")

    record.revoked = True
    tokens = _issue_session_tokens(db, user, family_id=payload.get("family_id", record.family_id))
    return {"user": _serialize_user(user), **tokens}


def logout_session(db: Session, refresh_token: str, actor: str, org_id: str) -> None:
    """Revoke the refresh token family on explicit logout."""
    record = db.query(RefreshToken).filter(RefreshToken.token_hash == hash_token(refresh_token)).first()
    if record and record.organization_id == org_id:
        db.query(RefreshToken).filter(RefreshToken.family_id == record.family_id).update({"revoked": True})
        write_audit(
            db,
            organization_id=org_id,
            actor=actor,
            action="iam.logout",
            resource_type="session",
            resource_id=record.family_id,
        )


def request_password_reset(db: Session, email: str) -> str | None:
    """Generate a single-use password reset token (valid for 30 minutes)."""
    user = db.query(User).filter(User.email == email.strip().lower()).first()
    if not user:
        return None
    raw_token = secrets.token_urlsafe(32)
    user.password_reset_token_hash = hash_token(raw_token)
    user.password_reset_expires_at = utc_now() + timedelta(minutes=30)
    db.flush()
    write_audit(
        db,
        organization_id=user.organization_id,
        actor=user.email,
        action="iam.password_reset_requested",
        resource_type="user",
        resource_id=user.id,
        emit_event=False,
    )
    return raw_token


def confirm_password_reset(db: Session, token: str, new_password: str) -> None:
    """Verify reset token, update Argon2id password, and revoke active sessions."""
    token_digest = hash_token(token)
    user = db.query(User).filter(User.password_reset_token_hash == token_digest).first()
    if not user or not user.password_reset_expires_at or not user.is_active:
        raise HTTPException(status_code=400, detail="Invalid or expired password reset token")
    exp = user.password_reset_expires_at
    if exp.tzinfo is None:
        exp = exp.replace(tzinfo=timezone.utc)
    if exp < utc_now():
        raise HTTPException(status_code=400, detail="Password reset token has expired")

    user.password_hash = hash_password(new_password)
    user.password_reset_token_hash = None
    user.password_reset_expires_at = None
    user.failed_attempts = 0
    user.locked_until = None
    db.query(RefreshToken).filter(RefreshToken.user_id == user.id).update({"revoked": True})
    db.flush()
    write_audit(
        db,
        organization_id=user.organization_id,
        actor=user.email,
        action="iam.password_reset_completed",
        resource_type="user",
        resource_id=user.id,
    )


def create_org_user(
    db: Session,
    *,
    org_id: str,
    actor: str,
    email: str,
    full_name: str,
    password: str,
    role: str,
) -> dict:
    """Create a user inside the caller's organization with an explicit RBAC role."""
    if role not in ROLES or role == "super_admin":
        raise HTTPException(status_code=400, detail=f"Invalid role; choose from {ROLES[1:]}")
    normalized = email.strip().lower()
    if db.query(User).filter(User.email == normalized).first():
        raise HTTPException(status_code=409, detail="Email already registered")
    user = User(
        organization_id=org_id,
        email=normalized,
        full_name=full_name.strip(),
        password_hash=hash_password(password),
        role=role,
        is_active=True,
    )
    db.add(user)
    db.flush()
    write_audit(
        db,
        organization_id=org_id,
        actor=actor,
        action="iam.user_created",
        resource_type="user",
        resource_id=user.id,
        details={"email": user.email, "role": role},
    )
    return _serialize_user(user)


def create_org_api_key(db: Session, *, org_id: str, user_id: str, actor: str, name: str, role: str) -> dict:
    """Generate a scoped organization API key returning the secret once."""
    if role not in ROLES or role == "super_admin":
        raise HTTPException(status_code=400, detail="Invalid API key role")
    raw_key, prefix, key_hash = generate_api_key()
    key = ApiKey(
        organization_id=org_id,
        created_by=user_id,
        name=name.strip(),
        key_prefix=prefix,
        key_hash=key_hash,
        role=role,
    )
    db.add(key)
    db.flush()
    write_audit(
        db,
        organization_id=org_id,
        actor=actor,
        action="iam.api_key_created",
        resource_type="api_key",
        resource_id=key.id,
        details={"name": name, "prefix": prefix, "role": role},
    )
    return {
        "id": key.id,
        "name": key.name,
        "key_prefix": key.key_prefix,
        "role": key.role,
        "secret": raw_key,
        "created_at": key.created_at.isoformat(),
    }


def _serialize_user(user: User) -> dict:
    return {
        "id": user.id,
        "organization_id": user.organization_id,
        "email": user.email,
        "full_name": user.full_name,
        "role": user.role,
        "is_active": user.is_active,
        "mfa_enabled": user.mfa_enabled,
        "last_login_at": user.last_login_at.isoformat() if user.last_login_at else None,
        "created_at": user.created_at.isoformat(),
    }
