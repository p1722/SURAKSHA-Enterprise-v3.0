# Test & Verification Results — SURAKSHA Enterprise v3.0

Executed on macOS (Apple Silicon, Python 3.11.8, Node v24.13.0, Docker 29.10.1) on 2026-12-15.

## 1. Backend & Integration Test Suite (`.venv/bin/pytest -v`)
- **Result**: **14 passed in 2.97s** (0 failed, 0 skipped)
- `tests/test_api.py::test_health_endpoints` — PASSED
- `tests/test_api.py::test_overview_requires_auth_by_default` — PASSED
- `tests/test_api.py::test_legacy_demo_flow_with_registered_org` — PASSED
- `tests/test_v3_platform.py::test_iam_login_refresh_rotation_reuse_and_lockout` — PASSED
- `tests/test_v3_platform.py::test_password_reset_and_api_keys` — PASSED
- `tests/test_v3_platform.py::test_tenant_isolation_and_rbac` — PASSED
- `tests/test_v3_platform.py::test_dependency_graph_spof_blast_radius_and_service_crud` — PASSED
- `tests/test_v3_platform.py::test_monitoring_probes_and_prometheus_metrics` — PASSED
- `tests/test_v3_platform.py::test_recovery_safety_gating_fencing_and_rollback` — PASSED
- `tests/test_v3_platform.py::test_chaos_guardrails_integrity_ai_and_exports` — PASSED
- `tests/test_v3_platform.py::test_alembic_migrations_upgrade_head` — PASSED
- `tests/test_v3_platform.py::test_cross_tenant_idor_rollback_and_notifications` — PASSED
- `tests/test_v3_platform.py::test_direct_onboarding_scheduler_webhook_and_aws_sync` — PASSED
- `tests/test_v3_platform.py::test_totp_mfa_oidc_sso_deep_azure_and_ai_benchmark` — PASSED

## 2. Frontend Unit & Component Tests (`cd frontend && npm test`)
- **Result**: **3 passed in 604ms** (`vitest run`, `src/test/app.test.tsx`)

## 3. Frontend TypeScript & Production Build (`cd frontend && npm run build`)
- **Result**: **PASSED** (`tsc -b && vite build`, 2099 modules transformed, built in 1.48s)

## 4. Security Scan (`./scripts/security_scan.sh`)
- **Hardcoded secret pattern scan**: **PASSED** (0 matches)
- **`npm audit --omit=dev --audit-level=high`**: **PASSED** (`found 0 vulnerabilities`)
- **`pip check`**: **PASSED** (`No broken requirements found`)

## 5. Alembic Migrations (`alembic upgrade head`)
- **Result**: **PASSED** (`786f9fd505fa` → `86fb464de2c2, add sso and intelligence calibration`)

## 6. Concurrency Load Test (`scripts/load_test.py`)
- **Parameters**: `200` requests, `20` concurrent workers against Uvicorn (`GET /api/v1/health`)
- **Measured Result**: `duration_sec=0.387s`, `rps=516.73 req/s`, `errors=0`, `p50=29.69ms`, `p95=78.52ms`, `p99=123.13ms`

## 7. Docker Image Build
- **Result**: `docker build -t suraksha-enterprise:v3.0 .` — **PASSED** (22/22 steps, 14.8s)
