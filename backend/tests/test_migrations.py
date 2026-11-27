from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import Engine

from app.alembic_support import extension_tables, make_include_object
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
                "include_object": make_include_object(extension_tables(conn)),
            },
        )
        diff = compare_metadata(context, Base.metadata)

    assert diff == []


def test_extension_tables_are_detected(engine: Engine) -> None:
    with engine.connect() as conn:
        owned = extension_tables(conn)

    assert {"spatial_ref_sys", "topology", "layer"} <= owned
    assert "worker_heartbeat" not in owned


def test_migrations_downgrade_and_upgrade_cleanly(engine: Engine, alembic_cfg: Config) -> None:
    with engine.begin() as conn:
        alembic_cfg.attributes["connection"] = conn
        try:
            command.downgrade(alembic_cfg, "base")
            command.upgrade(alembic_cfg, "head")
        finally:
            alembic_cfg.attributes.pop("connection", None)
