from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import Engine

from app.alembic_support import include_object
from app.models import Base


def test_models_match_migrations(engine: Engine) -> None:
    """Fails when a model changed without a matching Alembic migration."""
    with engine.connect() as conn:
        context = MigrationContext.configure(
            conn, opts={"compare_type": True, "include_object": include_object}
        )
        diff = compare_metadata(context, Base.metadata)

    assert diff == []


def test_migrations_downgrade_and_upgrade_cleanly(engine: Engine, alembic_cfg: Config) -> None:
    with engine.begin() as conn:
        alembic_cfg.attributes["connection"] = conn
        try:
            command.downgrade(alembic_cfg, "base")
            command.upgrade(alembic_cfg, "head")
        finally:
            alembic_cfg.attributes.pop("connection", None)
