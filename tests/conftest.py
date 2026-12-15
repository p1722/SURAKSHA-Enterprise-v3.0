"""Pytest fixtures providing isolated temporary SQLite databases per test module."""

from pathlib import Path
import pytest
from fastapi.testclient import TestClient

from backend.app.core.security import rate_limiter


@pytest.fixture()
def isolated_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Yield a FastAPI TestClient backed by an isolated temporary SQLite database."""
    db_file = tmp_path / "test_suraksha.db"
    monkeypatch.setenv("SURAKSHA_DB", str(db_file))
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("SURAKSHA_API_KEY", raising=False)
    monkeypatch.setenv("SURAKSHA_ALLOW_ANONYMOUS_DEMO", "false")
    monkeypatch.setenv("SURAKSHA_ENABLE_SCHEDULER", "false")
    monkeypatch.setenv("JWT_SECRET_KEY", "test-only-ephemeral-secret-key-at-least-32-bytes")

    from backend.app.core.config import get_settings

    get_settings.cache_clear()
    rate_limiter._buckets.clear()

    from backend.app.main import create_app

    app = create_app()
    with TestClient(app) as client:
        yield client
