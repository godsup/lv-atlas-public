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

    # Agent newsroom (M4). Without an API key the newsroom stays idle; nothing else changes.
    anthropic_api_key: SecretStr | None = None
    newsroom_enabled: bool = True
    # A hard stop: no model call starts once today's spend (Riga time) reaches this.
    llm_daily_budget_usd: float = Field(default=2.0, ge=0)
    model_scout: str = "claude-haiku-5-5"
    model_extractor: str = "claude-haiku-5-5"
    model_writer: str = "claude-opus-5-5"
    model_factchecker: str = "claude-opus-5-5"
    scout_every_hours: int = Field(default=6, ge=1)
    # At most this many new candidates per scout run, each scoring at least scout_min_score.
    scout_max_candidates: int = Field(default=2, ge=0)
    scout_min_score: int = Field(default=7, ge=0, le=10)

    # Weather layers (M6), from Open-Meteo. The free API is for non-commercial use only; with
    # a paid plan set the key (requests then go to the customer endpoint).
    weather_enabled: bool = True
    weather_refresh_hours: int = Field(default=3, ge=1, le=24)
    open_meteo_api_key: SecretStr | None = None

    # Military planes (adsb.lol) and ships (Digitraffic) on the globe. Without an adsb.lol key,
    # planes are never fetched more often than its free daily quota allows (every 180 s).
    military_enabled: bool = True
    military_aircraft_seconds: int = Field(default=240, ge=30)
    military_ships_seconds: int = Field(default=300, ge=60)
    adsb_lol_api_key: SecretStr | None = None

    # The site's public address, e.g. "https://example.lv", for share previews and the sitemap.
    # Unset: taken from each request (fine locally; set it in production).
    public_site_url: str | None = None
    # Baltic Watch (the owner's monitoring dashboard): a JSON endpoint of signals for the scout.
    # Unset: the adapter stays a stub that returns nothing.
    baltic_watch_url: str | None = None

    # Admin sign-in. Set the hash with `python -m app.admin password`; until then nobody can
    # sign in.
    admin_username: str = "admin"
    admin_password_hash: SecretStr | None = None
    admin_session_hours: int = Field(default=12, ge=1)
    # Send the session cookie over HTTPS only (turn off only for plain-HTTP local testing).
    admin_cookie_secure: bool = True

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
