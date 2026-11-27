"""Alembic environment. Builds the database URL from the app settings, never from alembic.ini."""

from logging.config import fileConfig

from alembic import context
from geoalchemy2 import alembic_helpers
from sqlalchemy import Connection, create_engine, pool

from app.alembic_support import make_include_object
from app.config import get_settings
from app.models import Base

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata

CONFIGURE_OPTIONS = {
    "target_metadata": target_metadata,
    "compare_type": True,
    # GeoAlchemy2 hooks: render spatial columns and indexes correctly in autogenerate.
    "process_revision_directives": alembic_helpers.writer,
    "render_item": alembic_helpers.render_item,
}


def run_migrations_offline() -> None:
    # Offline mode only renders SQL; with no database to ask, no extension tables are known.
    context.configure(
        url=get_settings().database_url.render_as_string(hide_password=False),
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        include_object=make_include_object(None),
        **CONFIGURE_OPTIONS,
    )
    with context.begin_transaction():
        context.run_migrations()


def _run(connection: Connection) -> None:
    # Run nothing on `connection` before begin_transaction(): an open transaction makes
    # Alembic skip its commit (see make_include_object). test_cli_upgrade_commits_the_migration
    # guards this.
    context.configure(
        connection=connection,
        include_object=make_include_object(connection),
        **CONFIGURE_OPTIONS,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    # Tests hand in an open connection; everything else connects with the app settings.
    connection = config.attributes.get("connection")
    if connection is not None:
        _run(connection)
        return
    engine = create_engine(get_settings().database_url, poolclass=pool.NullPool)
    with engine.connect() as conn:
        _run(conn)


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
