"""Argon2id password hashing, JWT rotation, API keys, RBAC, and rate limiting."""

from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import secrets
import threading
import time
import uuid

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
import jwt

from backend.app.core.config import get_settings

_ph = PasswordHasher(time_cost=2, memory_cost=65536, parallelism=2)

ROLES = (
    "super_admin",
    "org_admin",
    "infra_admin",
    "sre_engineer",
    "security_analyst",
    "auditor",
    "read_only",
)

ROLE_PERMISSIONS: dict[str, set[str]] = {
    "super_admin": {"*"},
    "org_admin": {
        "org:read",
        "org:manage",
        "iam:manage",
        "services:read",
        "services:write",
        "discovery:run",
        "monitoring:write",
        "risk:read",
        "incidents:read",
        "incidents:write",
        "recovery:assess",
        "recovery:approve",
        "recovery:execute",
        "chaos:run",
        "integrity:manage",
        "audit:read",
        "analytics:export",
        "notifications:manage",
    },
    "infra_admin": {
        "org:read",
        "services:read",
        "services:write",
        "discovery:run",
        "monitoring:write",
        "risk:read",
        "incidents:read",
        "incidents:write",
        "recovery:assess",
        "recovery:execute",
        "integrity:manage",
        "audit:read",
        "analytics:export",
    },
    "sre_engineer": {
        "org:read",
        "services:read",
        "services:write",
        "discovery:run",
        "monitoring:write",
        "risk:read",
        "incidents:read",
        "incidents:write",
        "recovery:assess",
        "recovery:execute",
        "chaos:run",
        "integrity:manage",
        "audit:read",
        "analytics:export",
        "notifications:manage",
    },
    "security_analyst": {
        "org:read",
        "services:read",
        "risk:read",
        "incidents:read",
        "incidents:write",
        "recovery:assess",
        "recovery:approve",
        "audit:read",
        "analytics:export",
    },
    "auditor": {
        "org:read",
        "services:read",
        "risk:read",
        "incidents:read",
        "recovery:assess",
        "audit:read",
        "analytics:export",
    },
    "read_only": {
        "org:read",
        "services:read",
        "risk:read",
        "incidents:read",
    },
}


def has_permission(role: str, permission: str) -> bool:
    """Return True if the RBAC role grants the requested permission."""
    perms = ROLE_PERMISSIONS.get(role, set())
    return "*" in perms or permission in perms


def hash_password(password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    return _ph.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """Verify a plaintext password against an Argon2id hash."""
    try:
        return _ph.verify(password_hash, password)
    except VerifyMismatchError:
        return False


def hash_token(token: str) -> str:
    """Return deterministic SHA-256 hex digest for refresh tokens and API keys."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def generate_api_key() -> tuple[str, str, str]:
    """Return (plaintext_key, prefix, sha256_hash) for a new API key."""
    raw = f"srk_{secrets.token_urlsafe(32)}"
    return raw, raw[:12], hash_token(raw)


def create_access_token(*, user_id: str, org_id: str, role: str, email: str) -> str:
    """Issue a short-lived signed JWT access token."""
    settings = get_settings()
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user_id,
        "org_id": org_id,
        "role": role,
        "email": email,
        "type": "access",
        "jti": str(uuid.uuid4()),
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=settings.access_token_expire_minutes)).timestamp()),
    }
    return jwt.encode(payload, settings.resolved_jwt_secret, algorithm=settings.jwt_algorithm)


def create_refresh_token(*, user_id: str, org_id: str, family_id: str) -> tuple[str, str, datetime]:
    """Issue a signed JWT refresh token returning (token, jti, expires_at)."""
    settings = get_settings()
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(days=settings.refresh_token_expire_days)
    jti = str(uuid.uuid4())
    payload = {
        "sub": user_id,
        "org_id": org_id,
        "family_id": family_id,
        "type": "refresh",
        "jti": jti,
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
    }
    token = jwt.encode(payload, settings.resolved_jwt_secret, algorithm=settings.jwt_algorithm)
    return token, jti, expires_at


def create_mfa_challenge_token(*, user_id: str, org_id: str, email: str) -> str:
    """Issue a short-lived (5 minute) MFA challenge token after password verification."""
    settings = get_settings()
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user_id,
        "org_id": org_id,
        "email": email,
        "type": "mfa_challenge",
        "jti": str(uuid.uuid4()),
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=5)).timestamp()),
    }
    return jwt.encode(payload, settings.resolved_jwt_secret, algorithm=settings.jwt_algorithm)


def create_sse_ticket(*, user_id: str | None, org_id: str, role: str, email: str) -> str:
    """Issue a short-lived (30 second) single-use SSE connection ticket to avoid JWTs in URLs."""
    settings = get_settings()
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user_id or email,
        "org_id": org_id,
        "role": role,
        "email": email,
        "type": "sse_ticket",
        "jti": str(uuid.uuid4()),
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=30)).timestamp()),
    }
    return jwt.encode(payload, settings.resolved_jwt_secret, algorithm=settings.jwt_algorithm)


def create_oidc_state_token(*, org_slug: str, nonce: str) -> str:
    """Issue a signed 10-minute OIDC state token binding org_slug and nonce."""
    settings = get_settings()
    now = datetime.now(timezone.utc)
    payload = {
        "org_slug": org_slug,
        "nonce": nonce,
        "type": "oidc_state",
        "jti": str(uuid.uuid4()),
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=10)).timestamp()),
    }
    return jwt.encode(payload, settings.resolved_jwt_secret, algorithm=settings.jwt_algorithm)


def decode_token(token: str, expected_type: str = "access") -> dict:
    """Decode and validate a JWT token, enforcing token type."""
    settings = get_settings()
    payload = jwt.decode(
        token,
        settings.resolved_jwt_secret,
        algorithms=[settings.jwt_algorithm],
    )
    if payload.get("type") != expected_type:
        raise jwt.InvalidTokenError(f"Expected {expected_type} token")
    return payload


def verify_constant_time(supplied: str, expected: str) -> bool:
    """Constant-time string comparison for API keys or secrets."""
    return bool(expected) and hmac.compare_digest(supplied.encode("utf-8"), expected.encode("utf-8"))


class SlidingWindowRateLimiter:
    """Rate limiter backed by Redis when configured, with thread-safe in-memory fallback."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._buckets: dict[str, deque[float]] = defaultdict(deque)
        self._redis = None

    def _get_redis(self):
        settings = get_settings()
        if not settings.redis_url:
            return None
        if self._redis is None:
            try:
                import redis

                client = redis.from_url(settings.redis_url, socket_connect_timeout=1)
                client.ping()
                self._redis = client
            except Exception:
                self._redis = False
        return self._redis if self._redis else None

    def allow(self, key: str, limit: int, window_seconds: int = 60) -> tuple[bool, int]:
        """Check whether key is within rate limit; returns (allowed, remaining)."""
        r = self._get_redis()
        if r is not None:
            try:
                bucket = f"rl:{key}:{int(time.time() // window_seconds)}"
                count = r.incr(bucket)
                if count == 1:
                    r.expire(bucket, window_seconds)
                return count <= limit, max(0, limit - int(count))
            except Exception:
                pass

        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            q = self._buckets[key]
            while q and q[0] < cutoff:
                q.popleft()
            if len(q) >= limit:
                return False, 0
            q.append(now)
            return True, max(0, limit - len(q))


rate_limiter = SlidingWindowRateLimiter()
