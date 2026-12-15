# Security Review — SURAKSHA Enterprise v3.0

## Verified Controls
- **Authentication & Passwords**: Argon2id hashing (`argon2-cffi`). Account lockout (`423`) persists across both password and MFA TOTP failures.
- **Two-Person Recovery Separation of Duties**: Requesters cannot self-approve their own recovery runs (`403 Forbidden`). Monotonic fencing tokens are stored on both `services.fencing_token` and `recovery_runs.fencing_token` and verified on execution (`409` abort on stale tokens).
- **JWT Secret Discipline**:
  - In `production` (`SURAKSHA_ENV=production`), startup refuses if `JWT_SECRET_KEY` is missing or shorter than 32 characters (multi-worker processes must share the same configured `JWT_SECRET_KEY`).
  - In `development`/`test`, when `JWT_SECRET_KEY` is unset, SURAKSHA persists a random secret under `data/.dev_jwt_secret` (`0600`, gitignored) so multi-worker dev servers share one key instead of generating conflicting per-process keys.
- **Single-Use Challenge & SSE Tickets**: MFA challenges, OIDC anti-CSRF `state` tokens, and 30-second SSE stream tickets (`POST /api/v1/stream/ticket`) record consumed `jti` entries in `consumed_tokens` to block replay and keep long-lived JWTs out of URL query strings.
- **OIDC Callback Validation**: Enforces signed `state` verification, `nonce` match, and `email_verified === true` before provisioning or signing into an organization user.
- **Tenant Isolation**: All routes (including Prometheus `/api/v1/metrics`) filter strictly by `principal.organization_id`.
- **Container Hardening**: Non-root `suraksha` user (`UID 10001`) in `Dockerfile`.
