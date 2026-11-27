import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import Engine, text

from app.alembic_support import extension_tables, make_include_object
from app.config import Settings, get_settings
from app.models import Base


def test_models_match_migrations(engine: Engine) -> None:
    """Fails when a model changed without a matching Alembic migration.

    The test database has postgis_topology installed, like the postgis/postgis image, so
    this also proves autogenerate leaves extension-owned tables alone.
    """
    with engine.connect() as conn:
        context = MigrationContext.configure(
            conn,
            opts={
                "compare_type": True,
                "include_object": make_include_object(conn),
            },
        )
        diff = compare_metadata(context, Base.metadata)

    assert diff == []


def test_extension_tables_are_detected(engine: Engine) -> None:
    with engine.connect() as conn:
        owned = extension_tables(conn)

    assert {"spatial_ref_sys", "topology", "layer"} <= owned
    assert "worker_heartbeat" not in owned


def test_cli_upgrade_commits_the_migration(
    settings: Settings, engine: Engine, alembic_cfg: Config, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`alembic upgrade head` the way the CLI and the migrate container run it.

    env.py then opens its own connection. Anything that leaves a transaction open before
    Alembic starts its own makes Alembic skip the commit, and the migration is silently
    rolled back when the connection closes.
    """
    with engine.begin() as conn:
        alembic_cfg.attributes["connection"] = conn
        try:
            command.downgrade(alembic_cfg, "base")
        finally:
            alembic_cfg.attributes.pop("connection", None)

    monkeypatch.setenv("POSTGRES_DB", settings.postgres_db)  # point env.py at the test DB
    get_settings.cache_clear()
    try:
        command.upgrade(alembic_cfg, "head")  # no connection handed in: the CLI path
    finally:
        get_settings.cache_clear()

    with engine.connect() as conn:
        table = conn.execute(text("SELECT to_regclass('public.worker_heartbeat')")).scalar()
    assert table is not None


def test_migrations_downgrade_and_upgrade_cleanly(engine: Engine, alembic_cfg: Config) -> None:
    with engine.begin() as conn:
        alembic_cfg.attributes["connection"] = conn
        try:
            command.downgrade(alembic_cfg, "base")
            command.upgrade(alembic_cfg, "head")
        finally:
            alembic_cfg.attributes.pop("connection", None)
