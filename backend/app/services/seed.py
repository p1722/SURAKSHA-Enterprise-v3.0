"""Seed data helper for demo/sandbox simulated infrastructure topologies."""

from datetime import timedelta
import hashlib
import json

from sqlalchemy.orm import Session

from backend.app.db.base import utc_now
from backend.app.db.models import (
    BackupRecord,
    CloudIntegration,
    LedgerTransaction,
    MetricSample,
    MonitorCheck,
    RecoveryPolicy,
    Service,
    ServiceDependency,
)

DEMO_SERVICES = [
    {
        "slug": "web",
        "name": "Customer Web App",
        "provider": "simulated-local",
        "kind": "application",
        "environment": "staging",
        "region": "local-zone-a",
        "owner_team": "digital-experience",
        "criticality": "critical",
        "status": "healthy",
        "latency_ms": 42.0,
        "depends_on": ["api"],
    },
    {
        "slug": "api",
        "name": "Core API Gateway",
        "provider": "simulated-local",
        "kind": "api",
        "environment": "staging",
        "region": "local-zone-a",
        "owner_team": "platform-core",
        "criticality": "critical",
        "status": "healthy",
        "latency_ms": 65.0,
        "depends_on": ["db", "identity"],
    },
    {
        "slug": "db",
        "name": "Primary PostgreSQL Cluster",
        "provider": "simulated-local",
        "kind": "database",
        "environment": "staging",
        "region": "local-zone-a",
        "owner_team": "data-reliability",
        "criticality": "critical",
        "status": "healthy",
        "latency_ms": 18.0,
        "depends_on": [],
    },
    {
        "slug": "identity",
        "name": "Identity Provider (OIDC)",
        "provider": "simulated-external",
        "kind": "identity",
        "environment": "staging",
        "region": "global-iam",
        "owner_team": "security-iam",
        "criticality": "high",
        "status": "healthy",
        "latency_ms": 31.0,
        "depends_on": [],
    },
    {
        "slug": "payments",
        "name": "Payment Processor Adapter",
        "provider": "simulated-external",
        "kind": "external",
        "environment": "staging",
        "region": "us-east-sim",
        "owner_team": "payments-sre",
        "criticality": "critical",
        "status": "healthy",
        "latency_ms": 110.0,
        "depends_on": ["api"],
    },
    {
        "slug": "standby",
        "name": "Standby Recovery Cluster",
        "provider": "simulated-standby",
        "kind": "recovery",
        "environment": "dr-standby",
        "region": "local-zone-b",
        "owner_team": "sre-resilience",
        "criticality": "high",
        "status": "standby",
        "latency_ms": 0.0,
        "depends_on": ["db"],
    },
]


def seed_organization_baseline(db: Session, org_id: str, include_demo_services: bool = True) -> dict[str, Service]:
    """Seed baseline recovery policies and optionally simulated demo services for an organization."""
    now = utc_now()

    existing_policies = db.query(RecoveryPolicy).filter(RecoveryPolicy.organization_id == org_id).count()
    if existing_policies == 0:
        db.add_all(
            [
                RecoveryPolicy(
                    organization_id=org_id,
                    name="Approval-Gated Local Failover",
                    description="Require explicit operator approval, healthy standby capacity, and replication lag <= 30s before local recovery orchestration.",
                    enabled=True,
                    approval_required=True,
                    auto_failover_allowed=False,
                    max_replication_lag_sec=30.0,
                    max_backup_age_hours=24.0,
                ),
                RecoveryPolicy(
                    organization_id=org_id,
                    name="Zero Split-Brain Fencing",
                    description="Enforce monotonic fencing tokens and post-recovery health verification before resolving linked incidents.",
                    enabled=True,
                    approval_required=True,
                    auto_failover_allowed=False,
                    max_replication_lag_sec=15.0,
                    max_backup_age_hours=12.0,
                ),
            ]
        )

    existing_integrations = db.query(CloudIntegration).filter(CloudIntegration.organization_id == org_id).count()
    if existing_integrations == 0:
        db.add_all(
            [
                CloudIntegration(
                    organization_id=org_id,
                    provider="local-docker",
                    name="Local Docker Runtime Discovery",
                    mode="read_only",
                    status="ready",
                    region="localhost",
                    config_json=json.dumps({"socket": "docker-cli", "simulated": False}),
                ),
                CloudIntegration(
                    organization_id=org_id,
                    provider="aws",
                    name="Amazon Web Services (Read-Only Adapter)",
                    mode="read_only",
                    status="unconfigured",
                    region="us-east-1",
                    config_json=json.dumps({"required_env": ["AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"]}),
                ),
                CloudIntegration(
                    organization_id=org_id,
                    provider="azure",
                    name="Microsoft Azure (Read-Only Adapter)",
                    mode="read_only",
                    status="unconfigured",
                    region="eastus",
                    config_json=json.dumps({"required_env": ["AZURE_SUBSCRIPTION_ID", "AZURE_TENANT_ID"]}),
                ),
                CloudIntegration(
                    organization_id=org_id,
                    provider="gcp",
                    name="Google Cloud Platform (Read-Only Adapter)",
                    mode="read_only",
                    status="unconfigured",
                    region="us-central1",
                    config_json=json.dumps({"required_env": ["GOOGLE_APPLICATION_CREDENTIALS", "GCP_PROJECT_ID"]}),
                ),
                CloudIntegration(
                    organization_id=org_id,
                    provider="kubernetes",
                    name="Kubernetes Cluster (Read-Only Adapter)",
                    mode="read_only",
                    status="unconfigured",
                    region="k8s-cluster",
                    config_json=json.dumps({"required_env": ["KUBECONFIG"]}),
                ),
            ]
        )

    if not include_demo_services:
        db.flush()
        return {}

    slug_map: dict[str, Service] = {}
    for item in DEMO_SERVICES:
        svc = Service(
            organization_id=org_id,
            slug=item["slug"],
            name=item["name"],
            provider=item["provider"],
            kind=item["kind"],
            environment=item["environment"],
            region=item["region"],
            owner_team=item["owner_team"],
            criticality=item["criticality"],
            status=item["status"],
            is_simulated=True,
            probe_type="none",
            latency_ms=item["latency_ms"],
            error_rate_pct=0.0,
            availability_pct=99.98 if item["status"] != "standby" else 100.0,
            replication_lag_sec=1.2 if item["slug"] in ("db", "standby") else 0.0,
            backup_age_hours=2.0,
            metadata_json=json.dumps({"seed": "demo-v3", "note": "Simulated local infrastructure"}),
        )
        db.add(svc)
        db.flush()
        slug_map[item["slug"]] = svc

        for idx in range(5):
            sample_ts = now - timedelta(minutes=(5 - idx) * 5)
            jitter = (idx % 3 - 1) * 2.5 if item["latency_ms"] else 0.0
            db.add(
                MetricSample(
                    organization_id=org_id,
                    service_id=svc.id,
                    status=svc.status,
                    latency_ms=max(0.0, (item["latency_ms"] or 0.0) + jitter),
                    error_rate_pct=0.0,
                    cpu_pct=18.0 + idx * 1.5,
                    memory_pct=34.0 + idx * 0.8,
                    source="simulated-seed",
                    observed_at=sample_ts,
                )
            )

    for item in DEMO_SERVICES:
        src = slug_map[item["slug"]]
        for dep_slug in item["depends_on"]:
            tgt = slug_map[dep_slug]
            db.add(
                ServiceDependency(
                    organization_id=org_id,
                    source_service_id=src.id,
                    target_service_id=tgt.id,
                    dependency_type="runtime",
                )
            )

    # Explicitly link Standby Recovery Cluster to Primary PostgreSQL Cluster (not org-wide fallback)
    slug_map["db"].standby_service_id = slug_map["standby"].id
    db.flush()

    db.add(
        MonitorCheck(
            organization_id=org_id,
            service_id=slug_map["identity"].id,
            check_type="dns",
            target="localhost",
            interval_seconds=60,
            latency_threshold_ms=500.0,
            enabled=True,
            last_status="pending",
        )
    )

    db_svc = slug_map["db"]
    checksum = hashlib.sha256(f"{org_id}:{db_svc.id}:baseline-snap".encode()).hexdigest()
    db.add(
        BackupRecord(
            organization_id=org_id,
            service_id=db_svc.id,
            snapshot_name="pg-baseline-snap-001",
            checksum_sha256=checksum,
            size_mb=512.0,
            rpo_seconds=120,
            verified=True,
            restore_tested=True,
        )
    )

    # Seed transaction-safe test ledger entries
    for i in range(1, 4):
        idem = f"{org_id[:8]}-baseline-tx-{i}"
        tx_checksum = hashlib.sha256(f"{org_id}:acct-ops:{i * 1000}:{idem}".encode()).hexdigest()
        db.add(
            LedgerTransaction(
                organization_id=org_id,
                account_id="acct-ops",
                amount_cents=i * 1000,
                idempotency_key=idem,
                checksum=tx_checksum,
                reconciled=True,
            )
        )

    db.flush()
    return slug_map
