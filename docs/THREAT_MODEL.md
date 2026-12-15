# Threat Model — SURAKSHA Enterprise v3.0

| Threat Category | Attack Vector | Mitigation Implemented | Residual Risk / Operational Requirement |
|---|---|---|---|
| **Credential Stuffing / Brute Force** | Automated login attempts against `/auth/login` | Argon2id cost tuning, 5-attempt account lockout, sliding-window rate limiter | Enable MFA enrollment & WAF at edge in production |
| **Token Theft / Replay** | Stolen refresh token replayed after rotation | Refresh token SHA-256 hashing + family revocation on reuse | Enforce HTTPS/TLS termination in production |
| **Cross-Tenant IDOR** | Tenant B requesting Tenant A's incident/service UUID | Mandatory `organization_id == principal.organization_id` filter on all queries | Periodic authorization regression testing |
| **Split-Brain Failover** | Concurrent operators executing recovery simultaneously | Monotonic `fencing_token`, `idempotency_key`, approval gate | External cloud/DB fencing requires provider lock leases |
| **Destructive Chaos in Prod** | Accidental chaos run against production service | `environment == "production"` returns `403 Forbidden`; explicit approval required | Keep staging/sandbox IAM credentials separate from prod |
| **Fake Telemetry / Spoofing** | Mistaking local simulation for live infra | `is_simulated` flag + explicit `SIMULATED` vs `LIVE PROBE` UI badges | Operator training and runbook verification |
