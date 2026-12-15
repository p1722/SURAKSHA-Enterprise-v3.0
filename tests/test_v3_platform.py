"""Comprehensive unit & integration test suite for SURAKSHA Enterprise v3.0."""

from pathlib import Path
import subprocess
import sys


def _register(client, org_name: str, email: str, password: str = "Sup3rSecure!Pass", seed_demo: bool = True):
    res = client.post(
        "/api/v1/auth/register",
        json={
            "organization_name": org_name,
            "full_name": "Org Admin",
            "email": email,
            "password": password,
            "seed_demo": seed_demo,
        },
    )
    assert res.status_code == 201, res.text
    return res.json()


def test_iam_login_refresh_rotation_reuse_and_lockout(isolated_client):
    reg = _register(isolated_client, "Alpha Org", "alpha@example.com")
    refresh_1 = reg["refresh_token"]

    # Rotate refresh token
    rot = isolated_client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_1})
    assert rot.status_code == 200
    refresh_2 = rot.json()["refresh_token"]
    assert refresh_2 != refresh_1

    # Reusing revoked refresh_1 must trigger family revocation
    reuse = isolated_client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_1})
    assert reuse.status_code == 401
    revoked_family = isolated_client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_2})
    assert revoked_family.status_code == 401

    # Account lockout after 5 wrong passwords
    for _ in range(5):
        bad = isolated_client.post("/api/v1/auth/login", json={"email": "alpha@example.com", "password": "wrong"})
        assert bad.status_code == 401
    locked = isolated_client.post("/api/v1/auth/login", json={"email": "alpha@example.com", "password": "Sup3rSecure!Pass"})
    assert locked.status_code == 423


def test_password_reset_and_api_keys(isolated_client):
    reg = _register(isolated_client, "Key Org", "owner@keyorg.com")
    headers = {"Authorization": f"Bearer {reg['access_token']}"}

    # Create API key and authenticate with X-API-Key
    k_res = isolated_client.post("/api/v1/iam/api-keys", headers=headers, json={"name": "CI Key", "role": "sre_engineer"})
    assert k_res.status_code == 201
    secret_key = k_res.json()["secret"]
    key_id = k_res.json()["id"]

    me = isolated_client.get("/api/v1/auth/me", headers={"X-API-Key": secret_key})
    assert me.status_code == 200
    assert me.json()["auth_method"] == "api_key"

    # Revoke API key
    del_k = isolated_client.delete(f"/api/v1/iam/api-keys/{key_id}", headers=headers)
    assert del_k.status_code == 200
    assert isolated_client.get("/api/v1/auth/me", headers={"X-API-Key": secret_key}).status_code == 401

    # Password reset
    req_reset = isolated_client.post("/api/v1/auth/password-reset/request", json={"email": "owner@keyorg.com"})
    assert req_reset.status_code == 200
    reset_token = req_reset.json()["dev_reset_token"]
    conf = isolated_client.post(
        "/api/v1/auth/password-reset/confirm",
        json={"token": reset_token, "new_password": "BrandNew!Password123"},
    )
    assert conf.status_code == 200
    login_ok = isolated_client.post("/api/v1/auth/login", json={"email": "owner@keyorg.com", "password": "BrandNew!Password123"})
    assert login_ok.status_code == 200


def test_tenant_isolation_and_rbac(isolated_client):
    org_a = _register(isolated_client, "Tenant A", "admin@a.com")
    org_b = _register(isolated_client, "Tenant B", "admin@b.com", seed_demo=False)
    headers_a = {"Authorization": f"Bearer {org_a['access_token']}"}
    headers_b = {"Authorization": f"Bearer {org_b['access_token']}"}

    # Tenant B has 0 services while Tenant A has 6 seeded demo services
    assert len(isolated_client.get("/api/v1/services", headers=headers_a).json()) == 6
    assert len(isolated_client.get("/api/v1/services", headers=headers_b).json()) == 0

    # Tenant A creates read_only user; read_only cannot create services or execute recovery
    ro = isolated_client.post(
        "/api/v1/iam/users",
        headers=headers_a,
        json={"email": "viewer@a.com", "full_name": "Viewer", "password": "ViewerPass!123", "role": "read_only"},
    )
    assert ro.status_code == 201
    ro_login = isolated_client.post("/api/v1/auth/login", json={"email": "viewer@a.com", "password": "ViewerPass!123"}).json()
    ro_headers = {"Authorization": f"Bearer {ro_login['access_token']}"}

    assert isolated_client.get("/api/v1/services", headers=ro_headers).status_code == 200
    assert (
        isolated_client.post(
            "/api/v1/services",
            headers=ro_headers,
            json={"id": "svc-ro", "name": "Blocked Service"},
        ).status_code
        == 403
    )


def test_dependency_graph_spof_blast_radius_and_service_crud(isolated_client):
    reg = _register(isolated_client, "Topo Org", "topo@example.com")
    headers = {"Authorization": f"Bearer {reg['access_token']}"}

    deps = isolated_client.get("/api/v1/dependencies", headers=headers).json()
    assert deps["is_dag"] is True
    assert len(deps["single_points_of_failure"]) >= 1

    blast = isolated_client.get("/api/v1/blast-radius/db", headers=headers).json()
    slugs = {s["slug"] for s in blast["affected_services"]}
    assert {"db", "api", "web", "payments"}.issubset(slugs)

    # Register leaf service and prevent deleting parent with dependents
    add = isolated_client.post(
        "/api/v1/services",
        headers=headers,
        json={"id": "reporting", "name": "Reporting Worker", "depends_on": ["db"]},
    )
    assert add.status_code == 200
    assert isolated_client.delete("/api/v1/services/db", headers=headers).status_code == 409
    assert isolated_client.delete("/api/v1/services/reporting", headers=headers).status_code == 200


def test_monitoring_probes_and_prometheus_metrics(isolated_client):
    reg = _register(isolated_client, "Mon Org", "mon@example.com")
    headers = {"Authorization": f"Bearer {reg['access_token']}"}

    checks = isolated_client.get("/api/v1/monitoring/checks", headers=headers).json()
    assert len(checks) >= 1
    dns_check_id = checks[0]["id"]

    run = isolated_client.post(f"/api/v1/monitoring/checks/{dns_check_id}/run", headers=headers)
    assert run.status_code == 200
    assert run.json()["status"] in ("healthy", "degraded")

    # Add real database connectivity check
    db_chk = isolated_client.post(
        "/api/v1/monitoring/checks",
        headers=headers,
        json={"service_id": "db", "check_type": "database", "target": "internal"},
    )
    assert db_chk.status_code == 201
    db_run = isolated_client.post(f"/api/v1/monitoring/checks/{db_chk.json()['id']}/run", headers=headers)
    assert db_run.status_code == 200
    assert db_run.json()["status"] == "healthy"

    prom = isolated_client.get("/api/v1/metrics")
    assert prom.status_code == 200
    assert "suraksha_services_by_status" in prom.text


def test_recovery_safety_gating_fencing_and_rollback(isolated_client):
    reg = _register(isolated_client, "Rec Org", "rec@example.com")
    headers = {"Authorization": f"Bearer {reg['access_token']}"}

    # Cannot execute recovery on a healthy service
    healthy_exec = isolated_client.post(
        "/api/v1/recovery",
        headers=headers,
        json={"service_id": "api", "mode": "failover", "approval": True},
    )
    assert healthy_exec.status_code == 409

    # Inject outage
    sim = isolated_client.post(
        "/api/v1/simulations/failure",
        headers=headers,
        json={"service_id": "api", "failure_type": "unavailable"},
    ).json()
    inc_id = sim["incident_id"]

    # Unified readiness score consistency between /overview and /readiness
    ov_score = isolated_client.get("/api/v1/overview", headers=headers).json()["readiness_score"]
    rd_score = isolated_client.get("/api/v1/readiness", headers=headers).json()["score"]
    assert ov_score == rd_score

    # Approval=False must be rejected
    no_app = isolated_client.post(
        "/api/v1/recovery",
        headers=headers,
        json={"service_id": "api", "mode": "failover", "approval": False},
    )
    assert no_app.status_code == 400

    # Approved idempotent execution
    exec_ok = isolated_client.post(
        "/api/v1/recovery",
        headers=headers,
        json={
            "service_id": "api",
            "mode": "failover",
            "approval": True,
            "incident_id": inc_id,
            "idempotency_key": "idem-failover-1",
        },
    )
    assert exec_ok.status_code == 200
    body = exec_ok.json()
    assert body["verification_status"] == "verified"
    assert body["fencing_token"].startswith("fence-")

    # Idempotent replay returns same run_id
    replay = isolated_client.post(
        "/api/v1/recovery",
        headers=headers,
        json={
            "service_id": "api",
            "mode": "failover",
            "approval": True,
            "idempotency_key": "idem-failover-1",
        },
    )
    assert replay.status_code == 200
    assert replay.json()["run_id"] == body["run_id"]
    assert replay.json()["idempotent_replay"] is True

    # Linked incident was automatically resolved
    inc_detail = isolated_client.get(f"/api/v1/incidents/{inc_id}", headers=headers).json()
    assert inc_detail["status"] == "resolved"


def test_chaos_guardrails_integrity_ai_and_exports(isolated_client):
    reg = _register(isolated_client, "Chaos Org", "chaos@example.com")
    headers = {"Authorization": f"Bearer {reg['access_token']}"}

    # Production service cannot receive chaos injection
    isolated_client.post(
        "/api/v1/services",
        headers=headers,
        json={"id": "prod-checkout", "name": "Prod Checkout", "environment": "production", "criticality": "critical"},
    )
    blocked = isolated_client.post(
        "/api/v1/chaos/experiments",
        headers=headers,
        json={"service_id": "prod-checkout", "scenario": "api_failure", "approval": True},
    )
    assert blocked.status_code == 403

    # Staging chaos launch and safe termination
    exp = isolated_client.post(
        "/api/v1/chaos/experiments",
        headers=headers,
        json={"service_id": "web", "scenario": "network_latency", "approval": True, "duration_seconds": 15},
    )
    assert exp.status_code == 201
    exp_id = exp.json()["experiment_id"]

    # AI intelligence detects anomaly on degraded service
    ai = isolated_client.get("/api/v1/intelligence/insights", headers=headers).json()
    assert len(ai["anomalies"]) >= 1
    assert len(ai["limitations"]) >= 1

    term = isolated_client.post(f"/api/v1/chaos/experiments/{exp_id}/terminate", headers=headers)
    assert term.status_code == 200
    assert term.json()["service_restored"] is True

    # Data integrity: backup, restore drill, ledger tx + reconciliation
    bk = isolated_client.post(
        "/api/v1/integrity/backups",
        headers=headers,
        json={"service_id": "db", "snapshot_name": "snap-v3", "size_mb": 256, "rpo_seconds": 30},
    )
    assert bk.status_code == 201
    drill = isolated_client.post(f"/api/v1/integrity/backups/{bk.json()['id']}/restore-drill", headers=headers)
    assert drill.status_code == 200
    assert drill.json()["restore_tested"] is True

    rec = isolated_client.get("/api/v1/integrity/reconcile", headers=headers).json()
    assert rec["consistent"] is True

    # Discovery adapters report unconfigured honestly when no cloud credentials set
    disc = isolated_client.post("/api/v1/discovery/run", headers=headers, json={"provider": "aws"}).json()
    assert disc["status"] in ("unconfigured", "sdk_missing")

    # Analytics & PDF/CSV exports
    csv_resp = isolated_client.get("/api/v1/analytics/export/incidents.csv", headers=headers)
    assert csv_resp.status_code == 200
    assert "severity,status" in csv_resp.text

    pdf_resp = isolated_client.get("/api/v1/analytics/export/report.pdf", headers=headers)
    assert pdf_resp.status_code == 200
    assert pdf_resp.content.startswith(b"%PDF")


def test_alembic_migrations_upgrade_head(tmp_path: Path):
    """Verify Alembic migrations run cleanly from scratch on a fresh database."""
    db_file = tmp_path / "alembic_verify.db"
    env = {"PATH": "", **dict(__import__("os").environ), "SURAKSHA_DB": str(db_file)}
    env.pop("DATABASE_URL", None)
    alembic_bin = str(Path(sys.executable).parent / "alembic")
    proc = subprocess.run([alembic_bin, "upgrade", "head"], env=env, capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr + proc.stdout


def test_cross_tenant_idor_rollback_and_notifications(isolated_client):
    """Ensure Tenant B cannot access Tenant A resources, and verify recovery rollback + notification dispatch."""
    org_a = _register(isolated_client, "SecOrg A", "seca@example.com")
    org_b = _register(isolated_client, "SecOrg B", "secb@example.com")
    ha = {"Authorization": f"Bearer {org_a['access_token']}"}
    hb = {"Authorization": f"Bearer {org_b['access_token']}"}

    # Org A creates notification channel (unconfigured email -> skipped_unconfigured) and incident
    ch = isolated_client.post(
        "/api/v1/notifications/channels",
        headers=ha,
        json={"channel_type": "email", "name": "Ops Email", "target": "ops@seca.com", "min_severity": "SEV-2"},
    )
    assert ch.status_code == 201

    inc = isolated_client.post(
        "/api/v1/incidents",
        headers=ha,
        json={"service_id": "api", "title": "Tenant A Latency Spike", "severity": "SEV-1"},
    )
    assert inc.status_code == 201
    inc_id = inc.json()["id"]

    # Org B cannot read or modify Org A's incident
    assert isolated_client.get(f"/api/v1/incidents/{inc_id}", headers=hb).status_code == 404
    assert isolated_client.patch(f"/api/v1/incidents/{inc_id}", headers=hb, json={"status": "resolved"}).status_code == 404

    # Notification delivery recorded honestly as skipped_unconfigured without SMTP
    deliveries = isolated_client.get("/api/v1/notifications/deliveries", headers=ha).json()
    assert len(deliveries) >= 1
    assert deliveries[0]["status"] == "skipped_unconfigured"

    # Recovery rollback transitions service back to degraded
    rb = isolated_client.post(
        "/api/v1/recovery",
        headers=ha,
        json={"service_id": "api", "mode": "rollback", "approval": True, "incident_id": inc_id},
    )
    assert rb.status_code == 200
    assert rb.json()["status"] == "rolled_back"


def test_direct_onboarding_scheduler_webhook_and_aws_sync(isolated_client, monkeypatch):
    """Test 1-click live endpoint onboarding, due-probe scheduler, webhook ingestion, and mocked AWS sync."""
    reg = _register(isolated_client, "Direct Org", "direct@example.com")
    headers = {"Authorization": f"Bearer {reg['access_token']}"}

    # 1. Scheduler status + run-due executes pending checks automatically
    sched = isolated_client.get("/api/v1/monitoring/scheduler/status", headers=headers)
    assert sched.status_code == 200
    due = isolated_client.post("/api/v1/monitoring/run-due", headers=headers)
    assert due.status_code == 200
    assert due.json()["executed"] >= 1

    # 2. One-click Connect Live Endpoint (DNS localhost)
    conn = isolated_client.post(
        "/api/v1/onboarding/connect-endpoint",
        headers=headers,
        json={
            "id": "live-portal",
            "name": "Company Live Portal",
            "check_type": "dns",
            "target": "localhost",
            "environment": "production",
            "criticality": "critical",
            "interval_seconds": 30,
        },
    )
    assert conn.status_code == 201
    assert conn.json()["service"]["is_simulated"] is False
    assert conn.json()["initial_probe"]["status"] == "healthy"

    # 3. External webhook alert ingestion via scoped API key
    key_res = isolated_client.post(
        "/api/v1/iam/api-keys",
        headers=headers,
        json={"name": "Alertmanager Webhook", "role": "sre_engineer"},
    ).json()
    api_headers = {"X-API-Key": key_res["secret"]}

    alert_down = isolated_client.post(
        "/api/v1/ingest/alert",
        headers=api_headers,
        json={
            "service_slug": "checkout-worker",
            "service_name": "Checkout Worker",
            "status": "down",
            "severity": "SEV-1",
            "title": "Checkout Worker OOMKilled",
            "source": "prometheus-alertmanager",
        },
    )
    assert alert_down.status_code == 200
    inc_id = alert_down.json()["incident_id"]
    assert inc_id is not None

    # Healthy webhook auto-resolves correlated incident
    alert_ok = isolated_client.post(
        "/api/v1/ingest/alert",
        headers=api_headers,
        json={
            "service_slug": "checkout-worker",
            "status": "healthy",
            "severity": "SEV-1",
            "title": "Checkout Worker recovered",
            "source": "prometheus-alertmanager",
        },
    )
    assert alert_ok.status_code == 200
    assert isolated_client.get(f"/api/v1/incidents/{inc_id}", headers=headers).json()["status"] == "resolved"

    # 4. AWS read-only resource sync with mocked boto3 client
    class FakeEC2:
        def describe_instances(self):
            return {
                "Reservations": [
                    {"Instances": [{"InstanceId": "i-0abc123", "InstanceType": "t3.medium", "State": {"Name": "running"}, "Tags": [{"Key": "Name", "Value": "api-node-1"}]}]}
                ]
            }

    class FakeRDS:
        def describe_db_instances(self):
            return {"DBInstances": [{"DBInstanceIdentifier": "prod-pg", "Engine": "postgres", "DBInstanceStatus": "available"}]}

    class FakeEKS:
        def list_clusters(self):
            return {"clusters": ["prod-eks"]}

    class FakeBoto3:
        @staticmethod
        def client(name, region_name=None):
            return {"ec2": FakeEC2(), "rds": FakeRDS(), "eks": FakeEKS()}[name]

    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "AKIA_TEST")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "SECRET_TEST")
    monkeypatch.setattr("backend.app.services.discovery.importlib.util.find_spec", lambda mod: object() if mod == "boto3" else None)
    monkeypatch.setattr("backend.app.services.discovery.importlib.import_module", lambda mod: FakeBoto3 if mod == "boto3" else None)

    sync = isolated_client.post("/api/v1/discovery/run", headers=headers, json={"provider": "aws"})
    assert sync.status_code == 200
    assert sync.json()["status"] == "connected"
    assert len(sync.json()["discovered"]) == 3


def test_totp_mfa_oidc_sso_deep_azure_and_ai_benchmark(isolated_client, monkeypatch):
    """Test TOTP MFA flow, OIDC SSO config/authorize, Azure LRS detection, AI benchmark, and prod guard."""
    from backend.app.core.totp import compute_totp

    reg = _register(isolated_client, "Enterprise MFA Org", "mfa@example.com")
    headers = {"Authorization": f"Bearer {reg['access_token']}"}

    # 1. Provision & enable TOTP MFA
    setup = isolated_client.post("/api/v1/auth/mfa/setup", headers=headers)
    assert setup.status_code == 200
    secret = setup.json()["secret"]
    assert setup.json()["otpauth_uri"].startswith("otpauth://totp/")

    code = compute_totp(secret)
    enable = isolated_client.post("/api/v1/auth/mfa/enable", headers=headers, json={"code": code})
    assert enable.status_code == 200
    assert enable.json()["mfa_enabled"] is True

    # Two-step MFA login challenge
    step1 = isolated_client.post("/api/v1/auth/login", json={"email": "mfa@example.com", "password": "Sup3rSecure!Pass"})
    assert step1.status_code == 200
    assert step1.json()["mfa_required"] is True
    challenge_token = step1.json()["mfa_challenge_token"]

    step2 = isolated_client.post("/api/v1/auth/mfa/verify", json={"mfa_challenge_token": challenge_token, "code": compute_totp(secret)})
    assert step2.status_code == 200
    assert "access_token" in step2.json()

    # Disable MFA
    dis = isolated_client.post("/api/v1/auth/mfa/disable", headers=headers, json={"code": compute_totp(secret)})
    assert dis.status_code == 200
    assert dis.json()["mfa_enabled"] is False

    # 2. Enterprise OIDC SSO configuration & authorization URL
    sso_put = isolated_client.put(
        "/api/v1/auth/sso/config",
        headers=headers,
        json={
            "provider_name": "entra_id",
            "issuer_url": "https://login.microsoftonline.com/tenant-123/v2.0",
            "client_id": "client-abc",
            "default_role": "sre_engineer",
            "enabled": True,
        },
    )
    assert sso_put.status_code == 200
    org_slug = reg["organization"]["slug"]
    auth_url = isolated_client.get(
        f"/api/v1/auth/sso/authorize?org_slug={org_slug}&redirect_uri=https://suraksha.local/callback"
    )
    assert auth_url.status_code == 200
    assert "client_id=client-abc" in auth_url.json()["authorization_url"]

    # 3. AI Calibration & Reproducible Benchmark
    cal_put = isolated_client.put(
        "/api/v1/intelligence/calibration",
        headers=headers,
        json={"isolation_contamination": 0.15, "z_score_threshold": 2.2},
    )
    assert cal_put.status_code == 200
    bench = isolated_client.post("/api/v1/intelligence/benchmark", headers=headers)
    assert bench.status_code == 200
    assert bench.json()["f1_score"] >= 0.85

    # 4. Deep Azure Storage LRS detection with mocked Azure SDK
    class FakeSku:
        name = "Standard_LRS"

    class FakeStorageAcct:
        name = "indigostorage"
        sku = FakeSku()

    class FakeStorageClient:
        def __init__(self, *_a):
            pass

        class storage_accounts:
            @staticmethod
            def list():
                return [FakeStorageAcct()]

    class FakeAzureRes:
        id = "/subscriptions/sub1/resourceGroups/rg/providers/Microsoft.Storage/storageAccounts/indigostorage"
        name = "indigostorage"
        type = "Microsoft.Storage/storageAccounts"
        location = "centralindia"

    class FakeResClient:
        def __init__(self, *_a):
            pass

        class resources:
            @staticmethod
            def list():
                return [FakeAzureRes()]

    class FakeAzureMod:
        DefaultAzureCredential = lambda: object()
        ResourceManagementClient = FakeResClient
        StorageManagementClient = FakeStorageClient

    monkeypatch.setenv("AZURE_SUBSCRIPTION_ID", "sub-1")
    monkeypatch.setenv("AZURE_TENANT_ID", "ten-1")
    monkeypatch.setenv("AZURE_CLIENT_ID", "cli-1")
    monkeypatch.setenv("AZURE_CLIENT_SECRET", "sec-1")
    monkeypatch.setattr(
        "backend.app.services.discovery.importlib.util.find_spec",
        lambda mod: object() if mod.startswith("azure") else None,
    )
    monkeypatch.setattr("backend.app.services.discovery.importlib.import_module", lambda _m: FakeAzureMod)

    az_sync = isolated_client.post("/api/v1/discovery/run", headers=headers, json={"provider": "azure"})
    assert az_sync.status_code == 200
    assert az_sync.json()["status"] == "connected"
    assert az_sync.json()["discovered"][0]["storage_sku"] == "Standard_LRS"

    # 5. Production secret guardrail refuses startup with missing JWT_SECRET_KEY
    import pytest
    from fastapi.testclient import TestClient
    from backend.app.core.config import get_settings
    from backend.app.main import create_app

    monkeypatch.setenv("SURAKSHA_ENV", "production")
    monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
    get_settings.cache_clear()
    with pytest.raises(RuntimeError, match="JWT_SECRET_KEY"):
        with TestClient(create_app()):
            pass
    get_settings.cache_clear()
