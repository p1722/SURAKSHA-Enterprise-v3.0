# Contributing to SURAKSHA Enterprise

1. Create a feature branch from `main`.
2. Keep backend domain logic in `backend/app/services/` and Pydantic schemas in `backend/app/api/v1/schemas.py`.
3. Add Alembic migrations for any SQLAlchemy model changes (`alembic revision --autogenerate -m "..."`).
4. Add unit/integration tests in `tests/` using `isolated_client` so tests remain deterministic and isolated.
5. Verify `.venv/bin/pytest -v` and `cd frontend && npm run build` pass before opening a PR.
