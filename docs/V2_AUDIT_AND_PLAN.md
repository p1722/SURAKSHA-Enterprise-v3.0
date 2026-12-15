# SURAKSHA Enterprise v2.0 Audit & v3.0 Implementation Plan

## 1. Audit of Existing v2.0 Codebase

### Completed Features in v2.0
- **FastAPI Control API (`backend/main.py`)**: Provided health, overview, service listing/registration, dependencies, incidents, audit log, metrics, failure simulation, readiness indicator, recovery assessment/simulation, recovery runs, and environment reset.
- **SQLite Persistence**: WAL-mode SQLite schema (`services`, `incidents`, `audit`, `policies`, `recovery_runs`, `metrics`) with baseline seed data.
- **Single-File Dashboard (`frontend/index.html`)**: Dark-theme command center showing metrics, service inventory, readiness ring, dependency node cards, incident timeline, recovery assessment/simulation triggers, and audit trail.
- **Container & Launch Tooling**: `Dockerfile`, `docker-compose.yml`, `run_mac.sh`, `run_windows.bat`, `.env.example`, and initial docs (`README.md`, `docs/ARCHITECTURE.md`, `docs/ROADMAP.md`).

### Partially Implemented Features
- **Authentication**: Static `SURAKSHA_API_KEY` bearer check existed on backend routes, with no user accounts, RBAC, JWT, refresh rotation, or frontend token entry.
- **Policies**: `policies` table existed in SQLite, but no API endpoints or UI exposed or enforced policies.
- **Metrics & Recovery Runs**: `/api/v1/metrics/{service_id}` and `/api/v1/recovery-runs` existed in backend, but were never rendered in the dashboard.
- **Failure Types**: `latency` failure type was accepted by Pydantic schema, but behaved identically to `degraded`.

### Missing Features
- Multi-tenant organization isolation, Argon2id IAM, RBAC (7 roles), session/refresh rotation, lockout, API keys.
- Real infrastructure discovery adapters (Docker/local active probes + read-only AWS/Azure/GCP/Kubernetes interfaces) vs clearly labeled simulated providers.
- Active monitoring probes (HTTP, TCP, DNS, DB) with alert rules, Prometheus `/metrics`, and SSE real-time stream.
- Graph-theoretic dependency intelligence (NetworkX DAG, cycle detection, SPOF detection, depth, cascading failure).
- Explainable multi-factor Risk Engine with documented formulas and limitations.
- Full incident lifecycle (SEV-1..SEV-4, assignment, acknowledgement, RCA, escalation, post-incident reports).
- Recovery Intelligence & Orchestration (split-brain fencing, idempotency, verification, rollback, failback).
- Controlled Chaos Engineering lab with safety guardrails and auto-termination.
- Data integrity, backup verification, RPO/RTO tracking, and transaction reconciliation.
- Statistical/ML anomaly detection (`IsolationForest` + z-score) with confidence and limitations.
- React + TypeScript + Vite + Tailwind enterprise frontend with interactive React Flow graph and Recharts analytics.
- Alembic migrations, PostgreSQL/Redis support, PDF/CSV report generation, and notification delivery.

### Bugs, Security Weaknesses & Architectural Limitations Identified
1. **Unclosed SQLite Connections**: `with db() as c:` in Python `sqlite3` only commits/rolls back transactions and never closes the connection handle, leaking file descriptors on every request.
2. **Broken Frontend Auth**: Enabling `SURAKSHA_API_KEY` broke the v2.0 dashboard (`401`) because `frontend/index.html` sent no `Authorization` header.
3. **Inconsistent Readiness Scoring**: `/api/v1/overview` and `/api/v1/readiness` used conflicting penalty formulas (`22` vs `20` for `down`, open incident penalty vs missing standby penalty).
4. **Test Suite Pollution & Import Failure**: Running `pytest` directly failed with `ModuleNotFoundError: No module named 'backend'`, and `tests/test_api.py` mutated the live `data/suraksha.db` file instead of an isolated test database.
5. **Monolithic & Minified Source**: All backend logic was compressed into 138 lines (`backend/main.py`) and all UI into 5 minified lines (`frontend/index.html`), blocking maintainability and modular testing.
6. **Hardcoded Standby & Seed Logic**: `reset()` and `readiness()` hardcoded `'standby'` service ID rather than policy/role-driven recovery targets.

---

## 2. SURAKSHA Enterprise v3.0 Implementation Checklist

- [x] Audit v2.0 codebase and environment capabilities
- [ ] Modular FastAPI + SQLAlchemy 2.0 + Alembic backend (`PostgreSQL` + `SQLite` dev/test, `Redis` + in-memory fallback)
- [ ] IAM & Multi-Tenant Security (Argon2id, JWT access/refresh rotation, lockout, API keys, 7-role RBAC, tenant isolation)
- [ ] Infrastructure Discovery Engine (Local/Docker discovery + read-only AWS/Azure/GCP/K8s adapter architecture + labeled simulated-local demo)
- [ ] Real-Time Monitoring Engine (HTTP/TCP/DNS/DB probes, Prometheus `/metrics`, SSE live stream, alert rules)
- [ ] Dependency Intelligence Engine (NetworkX DiGraph, cycle check, depth, SPOFs, blast radius, business impact)
- [ ] Explainable Risk Engine (documented weighted formula, historical snapshots, mitigations)
- [ ] Incident Management Engine (SEV-1..4, ownership, timeline, RCA, resolution, post-incident reports)
- [ ] Recovery Intelligence & Orchestration (safety checks, fencing tokens, idempotency, approval gating, verification, rollback)
- [ ] Chaos Engineering Module (local safe failure scenarios, environment lockouts, auto-termination)
- [ ] Data Integrity & Transaction Reconciliation (backup records, checksum verification, ledger consistency)
- [ ] AI & Predictive Intelligence (`IsolationForest` + z-score anomaly detection, incident correlation, evidence/limitations)
- [ ] Analytics, Reporting (CSV + PDF) & Notifications (Webhook, Slack, Teams, SMTP)
- [ ] Enterprise React + TypeScript + Vite + Tailwind + React Flow + Recharts Frontend
- [ ] Comprehensive Pytest Suite, Frontend Build Verification, Docker Compose Stack, Full Documentation, and `SURAKSHA-Enterprise-v3.0.zip`
