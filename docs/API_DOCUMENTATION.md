# API Documentation — SURAKSHA Enterprise v3.0

Interactive OpenAPI documentation is available at `/docs` (Swagger UI) and `/redoc` when the server is running.

## Authentication Headers
- `Authorization: Bearer <access_token>` (JWT from `/api/v1/auth/register` or `/api/v1/auth/login`)
- `X-API-Key: srk_<secret>` (Organization-scoped API key from `/api/v1/iam/api-keys`)

## Endpoints Summary (`/api/v1`)

| Domain | Method & Path | Description |
|---|---|---|
| Health | `GET /health`, `/health/live`, `/health/ready`, `GET /metrics` | Health checks & Prometheus metrics |
| IAM | `POST /auth/register`, `/auth/login`, `/auth/mfa/verify`, `/auth/refresh`, `/auth/logout` | Tenant onboarding, 2-step TOTP MFA & rotating JWT sessions |
| IAM | `POST /auth/mfa/setup`, `/auth/mfa/enable`, `/auth/mfa/disable` | RFC 6238 TOTP MFA provisioning & enforcement |
| IAM | `GET/PUT /auth/sso/config`, `GET /auth/sso/authorize`, `POST /auth/sso/callback` | Enterprise OIDC/SSO federation |
| IAM | `POST /auth/password-reset/request`, `/auth/password-reset/confirm`, `GET /auth/me` | Password reset & caller profile |
| IAM | `GET/POST /iam/users`, `PATCH /iam/users/{id}/role`, `GET/POST/DELETE /iam/api-keys` | Org RBAC user & API key management |
| Overview | `GET /overview`, `GET /readiness` | Unified KPIs and readiness indicator |
| Inventory | `GET/POST /services`, `DELETE /services/{id}` | Filtered/paginated service CRUD |
| Discovery | `GET /discovery/integrations`, `POST /discovery/run` | Docker inspection & read-only AWS/Azure/GCP/K8s sync |
| Onboarding & Ingest | `POST /onboarding/connect-endpoint`, `POST /ingest/alert` | 1-click live app onboarding & external alert webhook ingestion |
| Topology | `GET /dependencies`, `GET /blast-radius/{service_id}` | NetworkX DAG, SPOFs, blast radius |
| Monitoring | `GET/POST /monitoring/checks`, `POST /monitoring/checks/{id}/run`, `POST /monitoring/run-due`, `GET /monitoring/scheduler/status`, `POST /.../suppress`, `GET /metrics/{service_id}` | Active probes, background scheduler & telemetry |
| Risk | `GET /risk`, `POST /risk/snapshot`, `GET /risk/snapshots` | Explainable risk scores & history |
| Incidents | `GET/POST /incidents`, `GET/PATCH /incidents/{id}` | SEV-1..4 lifecycle, RCA, timeline |
| Recovery | `GET /policies`, `PATCH /policies/{id}`, `POST /recovery`, `POST /recovery/requests`, `POST /recovery/runs/{id}/approve`, `POST /recovery/runs/{id}/execute`, `POST /recovery/runs/{id}/rollback`, `GET /recovery-runs` | Readiness assessment, 2-person approval, fenced execution & snapshot rollback |
| Chaos | `GET/POST /chaos/experiments`, `POST /chaos/experiments/{id}/terminate` | Safe local chaos scenarios |
| Integrity | `GET/POST /integrity/backups`, `POST /integrity/backups/{id}/restore-drill`, `GET/POST /integrity/ledger`, `GET /integrity/reconcile` | Backups, drills, ledger reconciliation |
| AI | `GET /intelligence/insights`, `GET/PUT /intelligence/calibration`, `POST /intelligence/benchmark` | IsolationForest anomalies, hyperparameter tuning & F1 benchmark |
| Analytics | `GET /analytics/summary`, `GET /analytics/export/incidents.csv`, `GET /analytics/export/report.pdf` | SRE metrics & CSV/PDF reports |
| Alerts | `GET/POST/DELETE /notifications/channels`, `GET /notifications/deliveries` | Notification channels & delivery logs |
| Audit & SSE | `GET /audit`, `POST /stream/ticket`, `GET /stream/events`, `POST /reset` | Audit trail, single-use SSE tickets & baseline reset |
