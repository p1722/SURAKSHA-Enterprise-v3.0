# System Architecture — SURAKSHA Enterprise v3.0

## High-Level Modular Architecture

SURAKSHA v3.0 uses a modular, layered FastAPI monolith backed by SQLAlchemy 2.0 + Alembic migrations and a React TypeScript SPA, avoiding premature microservice complexity while maintaining strict module boundaries:

1. **Frontend SPA (`frontend/`)**: React 18, TypeScript, Vite, Tailwind CSS, React Flow, Recharts, TanStack Query, React Router. Connects to `/api/v1/*` and `/api/v1/stream/events` (SSE).
2. **API & Middleware Layer (`backend/app/main.py`, `backend/app/api/v1/routes_*.py`)**:
   - Single canonical entrypoint `backend.app.main:app` mounting domain routers (`routes_health`, `routes_iam`, `routes_inventory`, `routes_topology`, `routes_monitoring`, `routes_incidents`, `routes_recovery`, `routes_chaos`, `routes_intelligence`)
   - Correlation ID (`X-Request-ID`) & structured JSON logging
   - Sliding-window rate limiting (Redis or thread-safe in-memory fallback)
   - Security response headers (`nosniff`, `DENY`, `no-store`, `HSTS` in production)
   - Centralized exception handling
3. **IAM & Security Core (`backend/app/core/security.py`, `backend/app/services/iam.py`)**:
   - Argon2id password hashing (`argon2-cffi`)
   - JWT access tokens + rotating refresh tokens with reuse family revocation
   - 7-role RBAC permission matrix and strict `organization_id` scoping
4. **Domain Intelligence & Orchestration (`backend/app/services/`)**:
   - `discovery.py`: Local Docker CLI inspection + read-only AWS/Azure/GCP/K8s adapter diagnostics
   - `monitoring.py`: Async HTTP/TCP/DNS/DB probes, Prometheus `/metrics`, alert-incident correlation
   - `dependency.py`: NetworkX `DiGraph` cycle validation, topological layers, SPOF detection, blast radius
   - `risk.py`: Documented deterministic risk formula and unified readiness score
   - `incidents.py`: SEV-1..4 lifecycle, timeline events, RCA/resolution notes
   - `recovery.py`: Precondition assessment, fencing tokens, idempotency, verification, rollback
   - `chaos.py`: Controlled local failure scenarios with production lockouts
   - `data_integrity.py`: SHA-256 backup verification, restore drills, idempotent ledger reconciliation
   - `ai_intelligence.py`: `IsolationForest` + Z-score anomaly detection & root-cause ranking
   - `analytics.py` & `notifications.py`: MTTD/MTTR/RTO/RPO metrics, CSV/PDF exports, Webhook/Slack/Teams/Email dispatch

## Target Production Topology
- Stateless FastAPI workers behind TLS reverse proxy (Caddy/NGINX/ALB)
- Multi-AZ PostgreSQL primary + streaming replica with Alembic migrations
- Redis cluster for shared rate limiting and SSE fan-out
- Independent backup/restore drills via `scripts/backup_db.sh` and `scripts/restore_db.sh`
