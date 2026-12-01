"""Settings, read from environment variables.

In Docker, compose passes everything in as real environment variables. When the backend
runs directly on the host ("light mode"), it reads the shared .env at the repository root.
"""

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=("../.env", ".env"),  # relative to backend/, where the commands run
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"

    # 127.0.0.1 rather than localhost: compose publishes Postgres on IPv4 only, and on Windows
    # each refused IPv6 attempt costs a full connect timeout.
    postgres_host: str = "127.0.0.1"
    postgres_port: int = 5432
    postgres_user: str = "lv_atlas"
    postgres_password: SecretStr  # required: set it in .env
    postgres_db: str = "lv_atlas"
    # Without a timeout, psycopg on Windows waits forever on a refused connection, which would
    # hang /api/health exactly when the database is down. libpq's minimum is 2 seconds.
    db_connect_timeout_seconds: int = Field(default=3, ge=2)

    worker_name: str | None = None  # defaults to the container/host name
    worker_heartbeat_seconds: int = Field(default=30, ge=1)

    # Ingestion (M3). The worker only reads feeds that are in the database's registry, which
    # `python -m app.ingest sources` fills from app/ingest/sources.json.
    ingest_enabled: bool = True
    ingest_interval_minutes: int = Field(default=20, ge=5)
    # Kept for finding and checking stories only, then deleted.
    ingest_keep_days: int = Field(default=30, ge=1)
    # Sent with every request. Add a contact address once the site has one, e.g.
    # "lv-atlas/0.1 (+https://example.lv/about-our-bot)". The robots.txt product token is the
    # part before the slash.
    ingest_user_agent: str = "lv-atlas/0.1"
    ingest_host_delay_seconds: float = Field(default=2.0, ge=0)

    @property
    def database_url(self) -> URL:
        return URL.create(
            drivername="postgresql+psycopg",
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value(),
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
