# SURAKSHA Enterprise v3.0

**Vendor-Independent Digital Infrastructure Resilience Control Plane**

SURAKSHA focuses on three core operational workflows:
1. **Dependency Intelligence & Blast Radius**: Model services and dependencies in a NetworkX DAG, detect Single Points of Failure (SPOFs), reject circular dependencies, and preview cascading blast radius before outages occur.
2. **Recovery Readiness Assessment**: Evaluate linked standby health, strict per-service backup freshness, replication lag limits, and identity dependencies into one unified readiness score.
3. **Safe, Two-Person Approval-Based Recovery**: Enforce requester-vs-approver separation of duties, monotonic fencing tokens, live/provider post-recovery health verification, and state-snapshot rollback.

> **Honest Scope Statement**: Live HTTP/TCP/DNS/Database probes, local Docker container inspection, IAM/TOTP MFA, NetworkX dependency analysis, and SQLite/PostgreSQL persistence run directly on real local inputs. Chaos drills and local recovery simulations affect demonstration state unless connected to verified external services. Cloud adapters (AWS, Azure, GCP, Kubernetes) require real cloud account testing before claiming live cloud operation. See [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md) and [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md).

---

## Quick Start on macOS (Apple Silicon)

```bash
cp .env.example .env
# Optional for dev (auto-creates shared data/.dev_jwt_secret); mandatory in production:
# export JWT_SECRET_KEY="$(openssl rand -hex 32)"
chmod +x run_mac.sh
./run_mac.sh
```

Open **http://127.0.0.1:8000** (API docs: **http://127.0.0.1:8000/docs**).

## Quick Start with Docker Compose (PostgreSQL 16 + Redis 7)

```bash
export JWT_SECRET_KEY="$(openssl rand -hex 32)"
export POSTGRES_PASSWORD="change_me_strong_password"
docker compose up --build
```

> **Multi-Worker & Production JWT Requirement**: In `SURAKSHA_ENV=production`, `JWT_SECRET_KEY` (>= 32 characters) is **mandatory** and must be identical across all worker processes; startup refuses if omitted. In local development, SURAKSHA persists a shared random dev key in `data/.dev_jwt_secret` so multi-worker dev servers do not emit conflicting `401` errors.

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
