# Changelog

## v3.0.0 (2026-12-14)
- **Architecture**: Modular FastAPI + SQLAlchemy 2.0 + Alembic + PostgreSQL/SQLite + Redis/in-memory architecture.
- **IAM & Multi-Tenancy**: Argon2id hashing, JWT access + refresh rotation with reuse revocation, lockout throttling, password reset, scoped API keys, 7 RBAC roles, and strict `organization_id` isolation.
- **Discovery & Monitoring**: Local Docker inspection, honest read-only AWS/Azure/GCP/K8s adapter diagnostics, real HTTP/TCP/DNS/DB active probes, Prometheus `/metrics`, and SSE live stream.
- **Intelligence**: NetworkX dependency DAG, cycle prevention, SPOF detection, blast-radius analysis, explainable risk formula, and `IsolationForest` + Z-score anomaly detection.
- **Recovery & Chaos**: Fencing tokens, idempotency keys, policy approval gates, post-recovery verification, rollback, production chaos lockouts, backup restore drills, and transaction reconciliation.
- **Frontend**: Full React 18 + TypeScript + Vite + Tailwind CSS + React Flow + Recharts enterprise control plane with dark/light mode.

## v2.0.0
- Initial local FastAPI MVP, SQLite WAL persistence, and single-file HTML dashboard.
