"""SQLAlchemy 2.0 engine, session management, and SQLite WAL configuration."""

from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Iterator

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from backend.app.core.config import get_settings

_engines: dict[str, Engine] = {}
_session_factories: dict[str, sessionmaker[Session]] = {}


class Base(DeclarativeBase):
    """Base declarative class for all SURAKSHA ORM models."""


def utc_now() -> datetime:
    """Return timezone-aware UTC datetime."""
    return datetime.now(timezone.utc)


def _configure_sqlite(engine: Engine) -> None:
    """Enable foreign keys and WAL mode on SQLite connections."""

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.close()


def get_engine(database_url: str | None = None) -> Engine:
    """Return a cached SQLAlchemy Engine for the resolved database URL."""
    url = database_url or get_settings().resolved_database_url
    if url not in _engines:
        connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
        engine = create_engine(
            url,
            connect_args=connect_args,
            pool_pre_ping=True,
            future=True,
        )
        if url.startswith("sqlite"):
            _configure_sqlite(engine)
        _engines[url] = engine
        _session_factories[url] = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    return _engines[url]


def get_session_factory(database_url: str | None = None) -> sessionmaker[Session]:
    """Return sessionmaker bound to the active database engine."""
    url = database_url or get_settings().resolved_database_url
    get_engine(url)
    return _session_factories[url]


def get_db() -> Iterator[Session]:
    """FastAPI dependency yielding a transactional SQLAlchemy Session."""
    SessionLocal = get_session_factory()
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


@contextmanager
def session_scope(database_url: str | None = None) -> Iterator[Session]:
    """Context manager for background tasks, scripts, and CLI operations."""
    SessionLocal = get_session_factory(database_url)
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
