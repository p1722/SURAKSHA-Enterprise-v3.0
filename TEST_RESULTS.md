# Test & Verification Results — SURAKSHA Enterprise v3.0

Executed on macOS (Apple Silicon, Python 3.11.8, Node v24.13.0, Docker 29.10.1, PostgreSQL 16) on 2026-12-15.

## 1. Backend & Integration Test Suite — SQLite (`.venv/bin/pytest -v`)
- **Result**: **15 passed in 3.43s** (0 failed, 0 skipped)
- Includes dedicated tests for:
  - Two-person recovery approval (`403` self-approval rejected, separate approver required)
  - Fencing token mismatch (`409` abort on stale token)
  - Standby linking (`409` when service has no linked standby) & strict target backup freshness (no `OR` bypass)
  - Real post-recovery probe verification failure (`verification_failed`, incident kept `open`)
  - Pre-recovery state snapshot rollback (restores prior state & reopens incident; `409` if no snapshot exists)
  - OIDC state replay & `email_verified=false` rejection, MFA setup lockout guard, single-use SSE ticket, tenant-scoped `/api/v1/metrics`, and notification retry (`attempts=2`)

## 2. Backend & Integration Test Suite — PostgreSQL 16
- **Alembic Migrations on PostgreSQL 16**: **PASSED** (`786f9fd505fa` -> `86fb464de2c2` -> `9b010d2c88b0`)
- **Pytest on PostgreSQL 16** (`SURAKSHA_TEST_DATABASE_URL="postgresql+psycopg://..." .venv/bin/pytest -v`): **15 passed in 5.45s**

## 3. Frontend Unit & Component Tests (`cd frontend && npm test`)
- **Result**: **6 passed in 1.02s** (`vitest run`, `src/test/app.test.tsx`)

## 4. Frontend TypeScript & Production Build (`cd frontend && npm run build`)
- **Result**: **PASSED** (`tsc -b && vite build`, 2100 modules transformed, built in 1.55s, **0 chunk-size warnings**; largest chunk `charts-vendor` 402.16 kB)

## 5. Security Scan (`./scripts/security_scan.sh`)
- **Hardcoded secret pattern scan**: **PASSED** (0 matches)
- **`npm audit --omit=dev --audit-level=high`**: **PASSED** (`found 0 vulnerabilities`)
- **`pip check`**: **PASSED** (`No broken requirements found`)

## 6. Docker Image Build & Live Container Check
- Verified `docker build -t suraksha-enterprise:v3.0 .` and live `/api/v1/health` response (`200 OK`) after `alembic upgrade head`.
