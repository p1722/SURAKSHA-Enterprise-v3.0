# Database Schema & Migrations — SURAKSHA Enterprise v3.0

Managed via **SQLAlchemy 2.0** (`backend/app/db/models.py`) and **Alembic** (`alembic/`). Supports PostgreSQL 16 (`psycopg`) and SQLite WAL mode.

## Tables (18 Normalized Entities)

1. `organizations`: Tenant root (`id`, `name`, `slug`, `tier`, `is_active`).
2. `users`: Tenant-scoped users with Argon2id `password_hash`, `role`, `failed_attempts`, `locked_until`, password reset token hash/expiry.
3. `refresh_tokens`: Rotating refresh token records with `family_id` and `revoked` flag for reuse detection.
4. `api_keys`: SHA-256 hashed organization API keys (`key_prefix`, `role`, `is_active`).
5. `cloud_integrations`: Provider connection metadata (`local-docker`, `aws`, `azure`, `gcp`) and sync state.
6. `services`: Monitored/simulated services scoped by `(organization_id, slug)`, provenance (`is_simulated`), status, latency, availability, replication lag, backup age.
7. `service_dependencies`: Directed dependency edges (`source_service_id`, `target_service_id`).
8. `monitor_checks`: Active probe rules (`http`, `tcp`, `dns`, `database`), threshold, suppression window.
9. `metric_samples`: Time-series latency, error rate, CPU, and memory samples.
10. `risk_snapshots`: Historical organization risk and readiness snapshots.
11. `incidents`: SEV-1..4 incident records with ownership, RCA, resolution notes, timestamps.
12. `incident_events`: Immutable incident lifecycle timeline entries.
13. `recovery_policies`: Approval and replication/backup thresholds.
14. `recovery_runs`: Fenced, idempotent recovery execution logs (`fencing_token`, `idempotency_key`, `verification_status`).
15. `chaos_experiments`: Controlled chaos test runs and reports.
16. `backup_records`: Snapshot metadata, SHA-256 checksums, RPO, and restore-drill verification status.
17. `ledger_transactions`: Idempotent checksum-verified test transactions for reconciliation drills.
18. `notification_channels`, `notification_deliveries`, `audit_logs`: Alert routing, delivery history, and immutable organization audit logs.

## Running Migrations

```bash
alembic upgrade head
```
