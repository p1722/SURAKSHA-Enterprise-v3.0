"""Compatibility entrypoint re-exporting the SURAKSHA Enterprise v3.0 FastAPI app."""

from backend.app.main import app, create_app

__all__ = ["app", "create_app"]
