# SURAKSHA Enterprise v3.0

**Global Digital Infrastructure Resilience Platform** — Vendor-independent service resilience, NetworkX dependency intelligence, active monitoring, explainable risk scoring, incident command, controlled chaos engineering, and approval-gated recovery orchestration.

> **Safety & Simulation Boundary**: Local demonstration topologies (`simulated-local`, `simulated-external`, `simulated-standby`) are explicitly labeled **SIMULATED** in the UI and API. Read-only cloud adapters (AWS, Azure, GCP, Kubernetes) require explicit credentials and never fabricate undiscovered cloud resources.

---

## Key Capabilities

- **Multi-Tenant IAM & RBAC**: Argon2id password hashing, JWT access + refresh-token rotation with reuse revocation, account lockout throttling, password reset workflow, scoped API keys (`srk_...`), 7 RBAC roles, and strict `organization_id` tenant isolation.
- **Infrastructure Discovery Engine**: Real local Docker daemon container discovery + read-only AWS, Azure, GCP, and Kubernetes adapter diagnostics.
- **Real-Time Monitoring & Observability**: Active HTTP, TCP, DNS, and database probes, latency/error-rate time series, alert suppression, Prometheus `/api/v1/metrics`, Server-Sent Events (`/api/v1/stream/events`), and structured JSON logging.
- **NetworkX Dependency Intelligence**: Directed dependency graph, cycle rejection, topological depth, Single Points of Failure (SPOFs), shared dependencies, and cascading blast-radius analysis.
- **Explainable Risk Engine**: Weighted, documented formula evaluating availability, latency, error rate, blast radius, replication lag, backup freshness, and geographic concentration.
- **Incident Command Lifecycle**: SEV-1..SEV-4 severity, ownership, acknowledgement, root-cause analysis, timeline events, CSV/PDF reports, and severity-filtered notifications (Webhook, Slack, Teams, Email).
- **Recovery Intelligence & Orchestration**: Precondition evaluation, split-brain fencing tokens, idempotency keys, policy-gated human approval, post-recovery health verification, and rollback.
- **Chaos Engineering & Data Integrity**: Safe local chaos scenarios with production lockout guardrails, SHA-256 backup verification, restore drills, and idempotent transaction reconciliation.
- **AI Predictive Intelligence**: `IsolationForest` + Z-score anomaly detection and root-cause correlation with explicit confidence and limitations.
- **Enterprise React UI**: React 18, TypeScript, Vite, Tailwind CSS, React Flow interactive topology, Recharts analytics, TanStack Query, and light/dark themes.

---

## Quick Start on macOS (Apple Silicon)

```bash
chmod +x run_mac.sh
./run_mac.sh
```

Then open **http://127.0.0.1:8000** and click **Create Organization** to register your workspace admin account and explore the platform.

## Quick Start with Docker Compose (PostgreSQL + Redis + App)

```bash
docker compose up --build
```

## Documentation Index

- [System Architecture](docs/SYSTEM_ARCHITECTURE.md)
- [API Documentation](docs/API_DOCUMENTATION.md)
- [Database Schema](docs/DATABASE_SCHEMA.md)
- [Security Controls](docs/SECURITY.md)
- [Threat Model](docs/THREAT_MODEL.md)
- [macOS Installation](docs/INSTALLATION_MAC.md)
- [Windows 11 Installation](docs/INSTALLATION_WINDOWS.md)
- [Docker Deployment](docs/DOCKER_DEPLOYMENT.md)
- [Cloud Integration Guide](docs/CLOUD_INTEGRATION.md)
- [Recovery Runbook](docs/RECOVERY_RUNBOOK.md)
- [Testing Guide](docs/TESTING_GUIDE.md)
- [Troubleshooting](docs/TROUBLESHOOTING.md)
- [Contributing](docs/CONTRIBUTING.md)
- [Changelog](docs/CHANGELOG.md)
- [Implementation Status](IMPLEMENTATION_STATUS.md) · [Test Results](TEST_RESULTS.md) · [Known Limitations](KNOWN_LIMITATIONS.md) · [Security Review](SECURITY_REVIEW.md)
