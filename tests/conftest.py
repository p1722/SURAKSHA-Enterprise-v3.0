"""Pytest fixtures providing isolated temporary SQLite or real PostgreSQL databases per test."""

import os
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

from backend.app.core.config import get_settings
from backend.app.core.security import rate_limiter
from backend.app.db.base import Base, get_engine


@pytest.fixture()
def isolated_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Yield a FastAPI TestClient backed by an isolated SQLite DB or SURAKSHA_TEST_DATABASE_URL (PostgreSQL)."""
    pg_url = os.getenv("SURAKSHA_TEST_DATABASE_URL")
    if pg_url:
        monkeypatch.setenv("DATABASE_URL", pg_url)
        monkeypatch.delenv("SURAKSHA_DB", raising=False)
    else:
        db_file = tmp_path / "test_suraksha.db"
        monkeypatch.setenv("SURAKSHA_DB", str(db_file))
        monkeypatch.delenv("DATABASE_URL", raising=False)

    monkeypatch.delenv("SURAKSHA_API_KEY", raising=False)
    monkeypatch.setenv("SURAKSHA_ALLOW_ANONYMOUS_DEMO", "false")
    monkeypatch.setenv("SURAKSHA_ENABLE_SCHEDULER", "false")
    monkeypatch.setenv("SURAKSHA_EXPOSE_DEV_RESET_TOKEN", "true")
    monkeypatch.setenv("JWT_SECRET_KEY", "test-only-ephemeral-secret-key-at-least-32-bytes")

    get_settings.cache_clear()
    rate_limiter._buckets.clear()

    if pg_url:
        engine = get_engine(pg_url)
        Base.metadata.drop_all(bind=engine)
        Base.metadata.create_all(bind=engine)

    from backend.app.main import create_app

    app = create_app()
    with TestClient(app) as client:
        yield client
