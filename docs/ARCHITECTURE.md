# SURAKSHA Enterprise Architecture

## Current executable boundary
The local release implements a FastAPI control API, SQLite persistence (WAL mode), a browser dashboard, service inventory, dependency blast-radius calculation, incident/audit records, readiness heuristics and a recovery assessment/local simulation workflow.

## Safety boundary
Failure injection modifies only local service records. Recovery execution changes only local simulated service state. There are no provider SDK credentials, cloud mutation calls, live traffic routing, database replication, or payment integrations in this release.

## Production architecture target
1. Multi-zone control plane with quorum-backed state and independent failure domains.
2. Agent/collector layer using OpenTelemetry and provider read-only APIs.
3. Event ingestion with durable queue and replay semantics.
4. Topology graph with temporal dependency edges and ownership metadata.
5. Policy engine with signed policies, RBAC, approval workflow and immutable audit export.
6. Recovery adapters with idempotency, fencing tokens, precondition checks, staged traffic shifts and rollback.
7. Data recovery verification using application-specific consistency contracts.

## Required before production
Threat model, penetration test, secrets management, TLS, OIDC/SSO, tenant isolation, database migration strategy, HA database, backup/restore drills, rate limits, structured telemetry, SLOs, signed artifacts, SBOM, disaster recovery for the control plane and independent validation.
