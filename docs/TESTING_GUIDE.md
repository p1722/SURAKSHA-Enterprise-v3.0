# Testing Guide

## Backend Test Suite (Pytest — SQLite & PostgreSQL)

```bash
# Default isolated SQLite mode
.venv/bin/pytest -v

# Real PostgreSQL mode
SURAKSHA_TEST_DATABASE_URL="postgresql+psycopg://suraksha:pass@127.0.0.1:5432/suraksha_test" .venv/bin/pytest -v
```

## Frontend Vitest & Build

```bash
cd frontend
npm ci
npm test
npm run build
```

## Docker Build Verification

```bash
docker build -t suraksha-enterprise:verify .
```
