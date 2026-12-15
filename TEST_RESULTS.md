# Test & Verification Results — SURAKSHA Enterprise v3.0

> **Verification Attribution Note**: The outputs below were recorded by the implementation agent in the local macOS environment (Python 3.11.8, Node v24.13.0, Docker 29.10.1, PostgreSQL 16). Docker build, security scan, and test suite numbers have **not yet been independently re-run or confirmed by the reviewer**.

## 1. Backend & Integration Test Suite — SQLite (`.venv/bin/pytest -v`)
- **Result**: **15 passed in 3.57s** (0 failed, 0 skipped)
- Covers IAM/Argon2id/lockout, password reset token hiding in production, MFA setup/replay guard, OIDC state replay & `email_verified` enforcement, single-use SSE tickets, two-person recovery approval, fencing token mismatch abort, snapshot rollback, linked standby & strict backup freshness gate, `verified_simulated` enforcement, chaos production lockouts, backup restore drill, ledger reconciliation, AI calibration benchmark, and notification retry.

## 2. Backend & Integration Test Suite — PostgreSQL 16
- **Pytest on PostgreSQL 16** (`SURAKSHA_TEST_DATABASE_URL="postgresql+psycopg://..." .venv/bin/pytest -v`): **15 passed in 5.99s**

## 3. Frontend Unit & Component Tests (`cd frontend && npm test`)
- **Result**: **6 passed in 1.21s** (`vitest run`, `src/test/app.test.tsx`)

## 4. Frontend TypeScript & Production Build (`cd frontend && npm run build`)
- **Result**: **PASSED** (`tsc -b && vite build`, 2100 modules transformed, built in 1.57s, `0` chunk-size warnings)

## 5. Security Scan (`./scripts/security_scan.sh`) — *Agent-Run Only; Unconfirmed by Reviewer*
- Hardcoded secret regex scan (`0` matches), `npm audit --omit=dev --audit-level=high` (`found 0 vulnerabilities`), `pip check` (`No broken requirements found`).

## 6. Docker Image Build — *Agent-Run Only; Unconfirmed by Reviewer*
- Multi-stage `docker build -t suraksha-enterprise:v3.0 .` and `/api/v1/health` container smoke check (`200 OK`) previously verified prior to the final IAM/UI audit polish.
