"""Application configuration loaded from environment variables."""

from functools import lru_cache
import os
from pathlib import Path
import secrets
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[3]
DEFAULT_SQLITE_PATH = BASE_DIR / "data" / "suraksha_v3.db"
DEV_JWT_SECRET_FILE = BASE_DIR / "data" / ".dev_jwt_secret"


def _get_or_create_dev_jwt_secret() -> str:
    """Persist a random dev-only JWT secret under data/ so multi-worker dev shares one key."""
    DEV_JWT_SECRET_FILE.parent.mkdir(parents=True, exist_ok=True)
    if DEV_JWT_SECRET_FILE.exists():
        val = DEV_JWT_SECRET_FILE.read_text(encoding="utf-8").strip()
        if len(val) >= 32:
            return val
    val = secrets.token_urlsafe(48)
    DEV_JWT_SECRET_FILE.write_text(val, encoding="utf-8")
    try:
        os.chmod(DEV_JWT_SECRET_FILE, 0o600)
    except OSError:
        pass
    return val


class Settings(BaseSettings):
    """Runtime settings for SURAKSHA Enterprise v3.0."""

    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "SURAKSHA Enterprise Resilience Platform"
    app_version: str = "3.0.0"
    environment: str = Field(default="development", alias="SURAKSHA_ENV")
    debug: bool = Field(default=False, alias="SURAKSHA_DEBUG")

    database_url: str | None = Field(default=None, alias="DATABASE_URL")
    sqlite_path: str | None = Field(default=None, alias="SURAKSHA_DB")
    redis_url: str | None = Field(default=None, alias="REDIS_URL")

    jwt_secret_key: str | None = Field(default=None, alias="JWT_SECRET_KEY")
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 14

    legacy_api_key: str = Field(default="", alias="SURAKSHA_API_KEY")
    allow_anonymous_demo: bool = Field(default=False, alias="SURAKSHA_ALLOW_ANONYMOUS_DEMO")
    rate_limit_per_minute: int = Field(default=180, alias="SURAKSHA_RATE_LIMIT_PER_MIN")
    lockout_threshold: int = 5
    lockout_minutes: int = 15
    enable_scheduler: bool = Field(default=True, alias="SURAKSHA_ENABLE_SCHEDULER")
    scheduler_tick_seconds: int = Field(default=10, alias="SURAKSHA_SCHEDULER_TICK_SECONDS")

    allowed_origins: str = Field(
        default="http://127.0.0.1:8000,http://localhost:8000,http://127.0.0.1:5173,http://localhost:5173",
        alias="SURAKSHA_ALLOWED_ORIGINS",
    )

    smtp_host: str = Field(default="", alias="SMTP_HOST")
    smtp_port: int = Field(default=587, alias="SMTP_PORT")
    smtp_user: str = Field(default="", alias="SMTP_USER")
    smtp_password: str = Field(default="", alias="SMTP_PASSWORD")
    smtp_from: str = Field(default="suraksha@localhost", alias="SMTP_FROM")

    @property
    def resolved_database_url(self) -> str:
        """Resolve SQLAlchemy connection URL supporting PostgreSQL and SQLite."""
        env_db_url = os.getenv("DATABASE_URL") or self.database_url
        if env_db_url:
            return env_db_url
        env_sqlite = os.getenv("SURAKSHA_DB") or self.sqlite_path
        db_file = Path(env_sqlite) if env_sqlite else DEFAULT_SQLITE_PATH
        db_file.parent.mkdir(parents=True, exist_ok=True)
        return f"sqlite:///{db_file}"

    @property
    def resolved_jwt_secret(self) -> str:
        """Return configured JWT secret or shared local dev secret (production requires env var)."""
        configured = os.getenv("JWT_SECRET_KEY") or self.jwt_secret_key
        if configured:
            return configured
        if (os.getenv("SURAKSHA_ENV") or self.environment).lower() == "production":
            raise RuntimeError("Production configuration error: JWT_SECRET_KEY must be set.")
        return _get_or_create_dev_jwt_secret()

    @property
    def cors_origins(self) -> list[str]:
        """Parse comma-separated CORS allowed origins."""
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()
