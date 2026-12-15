# Testing Guide

## Backend Test Suite (Pytest)

```bash
.venv/bin/pytest -v
```

Tests automatically run against isolated temporary SQLite databases via `tests/conftest.py` (`tmp_path`), ensuring `data/` is never mutated during test runs.

## Alembic Migration Verification

```bash
SURAKSHA_DB=/tmp/test_mig.db .venv/bin/alembic upgrade head
```

## Frontend Typecheck & Production Build

```bash
cd frontend
npm ci
npm run build
```

## Docker Build Verification

```bash
docker build -t suraksha-enterprise:verify .
```
