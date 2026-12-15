"""Backwards-compatible core API smoke tests using isolated test storage."""


def test_health_endpoints(isolated_client):
    assert isolated_client.get("/api/v1/health").status_code == 200
    assert isolated_client.get("/api/v1/health/live").status_code == 200
    assert isolated_client.get("/api/v1/health/ready").status_code == 200


def test_overview_requires_auth_by_default(isolated_client):
    res = isolated_client.get("/api/v1/overview")
    assert res.status_code == 401


def test_legacy_demo_flow_with_registered_org(isolated_client):
    reg = isolated_client.post(
        "/api/v1/auth/register",
        json={
            "organization_name": "Smoke Org",
            "full_name": "Smoke Admin",
            "email": "smoke@example.com",
            "password": "StrongPassword!123",
            "seed_demo": True,
        },
    )
    assert reg.status_code == 201
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    ov = isolated_client.get("/api/v1/overview", headers=headers)
    assert ov.status_code == 200
    assert ov.json()["services_total"] >= 5

    sim = isolated_client.post(
        "/api/v1/simulations/failure",
        headers=headers,
        json={"service_id": "db", "failure_type": "unavailable"},
    )
    assert sim.status_code == 200

    assess = isolated_client.post(
        "/api/v1/recovery",
        headers=headers,
        json={"service_id": "db", "mode": "assess"},
    )
    assert assess.status_code == 200
    assert assess.json()["status"] == "assessment_only"
    assert assess.json()["safe_for_local_simulation"] is True
