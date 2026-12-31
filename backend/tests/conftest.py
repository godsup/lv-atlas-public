"""Shared fixtures.

Tests run against a real PostGIS database. Locally, start it first (`docker compose up -d db`);
CI uses a service container. A separate database (lv_atlas_test unless TEST_POSTGRES_DB says
otherwise) is created and migrated automatically.
"""

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.pool import NullPool

from app.config import Settings
from app.main import create_app

BACKEND_DIR = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def settings() -> Settings:
    return Settings(
        postgres_db=os.environ.get("TEST_POSTGRES_DB", "lv_atlas_test"),
        app_env="test",
    )


@pytest.fixture(scope="session")
def alembic_cfg() -> Config:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    return cfg


def _create_database_if_missing(settings: Settings) -> None:
    admin = create_engine(
        settings.database_url.set(database="postgres"), isolation_level="AUTOCOMMIT"
    )
    try:
        with admin.connect() as conn:
            exists = conn.execute(
                text("SELECT 1 FROM pg_database WHERE datname = :name"),
                {"name": settings.postgres_db},
            ).scalar()
            if not exists:
                quoted = conn.dialect.identifier_preparer.quote(settings.postgres_db)
                conn.execute(text(f"CREATE DATABASE {quoted}"))
    finally:
        admin.dispose()

    # Match the postgis/postgis image (CI and production), which installs postgis_topology
    # in the database it creates and adds the topology schema to the search path. Its own
    # short-lived connection, because the search path change applies to new sessions only.
    image_like = create_engine(settings.database_url, poolclass=NullPool)
    try:
        with image_like.begin() as conn:
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS postgis_topology CASCADE"))
    finally:
        image_like.dispose()


@pytest.fixture(scope="session")
def engine(settings: Settings, alembic_cfg: Config) -> Iterator[Engine]:
    _create_database_if_missing(settings)
    engine = create_engine(settings.database_url)
    with engine.begin() as conn:
        alembic_cfg.attributes["connection"] = conn
        try:
            command.upgrade(alembic_cfg, "head")
        finally:
            alembic_cfg.attributes.pop("connection", None)
    yield engine
    engine.dispose()


@pytest.fixture
def db(engine: Engine) -> Engine:
    """The migrated test database, emptied of rows earlier tests wrote."""
    with engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE worker_heartbeat, stories, sources, feed_items, feeds, item_clusters,"
                " outlets, candidates, source_texts, agent_runs, reviews, admin_sessions,"
                " caricatures, caricature_reviews, cast_members, parties, weather_snapshots,"
                " military_snapshots CASCADE"
            )
        )
    return engine


@pytest.fixture
def client(settings: Settings, db: Engine) -> Iterator[TestClient]:
    with TestClient(create_app(settings)) as test_client:
        yield test_client
