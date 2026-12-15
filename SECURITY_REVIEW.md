# Security Review — SURAKSHA Enterprise v3.0

## Verified Controls
- **Authentication & Password Storage**: Passwords hashed via Argon2id (`argon2-cffi`). Failed login counters and 15-minute account lockouts (`423`) commit explicitly prior to raising `401` so failed-attempt tracking is never rolled back.
- **Refresh Token Rotation & Reuse Detection**: Refresh tokens are stored as SHA-256 hashes with a `family_id`. Replaying any previously rotated refresh token revokes the entire token family immediately (`db.commit()` before raising `401`).
- **Tenant Isolation**: Every tenant query (`services`, `incidents`, `recovery_runs`, `chaos_experiments`, `backups`, `ledger`, `audit_logs`, `notifications`) filters strictly by `principal.organization_id`. Verified via cross-tenant IDOR tests (`404` when Tenant B requests Tenant A's incident).
- **RBAC Enforcement**: Endpoint dependencies enforce `require_permission(...)` across 7 roles (`super_admin`, `org_admin`, `infra_admin`, `sre_engineer`, `security_analyst`, `auditor`, `read_only`).
- **No Hardcoded Secrets**: No static admin passwords or cloud credentials exist in source control. If `JWT_SECRET_KEY` is omitted in local development, an ephemeral cryptographic key is generated per process; production deployments must set `JWT_SECRET_KEY` via environment variable.
- **Container Hardening**: `Dockerfile` runs the application as a non-root user (`suraksha`, UID `10001`).

## Pre-Production Recommendations
1. Terminate TLS 1.3 at an upstream reverse proxy / load balancer and enforce HTTPS-only cookies/redirects.
2. Supply a persistent 256-bit `JWT_SECRET_KEY` and PostgreSQL/Redis credentials via a secrets manager.
3. Enable TOTP MFA and OIDC/SSO integration for privileged roles (`org_admin`, `infra_admin`).
4. Run automated dependency (`pip-audit`, `npm audit`) and container image (`trivy`) scanning in CI before production releases.
