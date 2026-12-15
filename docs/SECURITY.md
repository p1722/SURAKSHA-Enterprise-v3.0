# Security Architecture & Controls

SURAKSHA Enterprise v3.0 aligns with OWASP ASVS foundational controls:

1. **Password Security**: Argon2id hashing (`time_cost=2, memory_cost=65536, parallelism=2`) via `argon2-cffi`. Plaintext passwords are never logged or stored.
2. **Session & Token Rotation**: Short-lived JWT access tokens (30m) + rotating refresh tokens (14d). Reusing a previously rotated refresh token revokes the entire `family_id`.
3. **Brute-Force Protection**: Automatic account lockout (`423 Locked`) for 15 minutes after 5 failed login attempts, plus per-IP sliding-window API rate limiting (`429 Too Many Requests`).
4. **RBAC & Multi-Tenant Isolation**: 7 explicit roles (`super_admin`, `org_admin`, `infra_admin`, `sre_engineer`, `security_analyst`, `auditor`, `read_only`). Every query filters strictly by `principal.organization_id`.
5. **API Keys & Secrets**: API keys (`srk_...`) are hashed with SHA-256 before storage and displayed only once at creation. Legacy static keys use `hmac.compare_digest`.
6. **HTTP Hardening**: `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, `Cache-Control: no-store` on `/api/*`, and strict CORS origins.
7. **SQL Injection & XSS Prevention**: Parameterized SQLAlchemy ORM queries throughout; React JSX auto-escaping in the frontend.
8. **Compliance Statement**: SURAKSHA implements technical controls supporting auditability, but does not claim ISO 27001, SOC 2, or RBI certification without an independent third-party audit.
