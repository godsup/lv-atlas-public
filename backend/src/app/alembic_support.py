"""Shared by migrations/env.py and the migration tests."""

from collections.abc import Callable

from geoalchemy2 import alembic_helpers
from sqlalchemy import Connection, text
from sqlalchemy.sql.schema import SchemaItem

IncludeObject = Callable[[SchemaItem, str | None, str, bool, SchemaItem | None], bool]

# Every table that belongs to an extension, e.g. PostGIS's spatial_ref_sys, or the topology
# and layer tables of postgis_topology, which the postgis/postgis image installs and adds
# to the search path. SQLAlchemy reflects every table visible on the search path.
_EXTENSION_TABLES = text(
    """
    SELECT c.relname
    FROM pg_class AS c
    JOIN pg_depend AS d
      ON d.classid = 'pg_class'::regclass AND d.objid = c.oid AND d.deptype = 'e'
    WHERE c.relkind IN ('r', 'p', 'v', 'm', 'f')
    """
)


def extension_tables(connection: Connection) -> frozenset[str]:
    return frozenset(connection.execute(_EXTENSION_TABLES).scalars())


def make_include_object(connection: Connection | None) -> IncludeObject:
    """Build Alembic's include_object filter.

    A table that exists in the database, has no model, and belongs to an extension is not
    ours to manage: without this, autogenerate would propose dropping it. Tables that do
    have a model are always compared, even if an extension owns a table of the same name.

    The extension lookup runs lazily, at the first comparison, inside Alembic's own
    transaction. Do NOT query in env.py before context.begin_transaction(): SQLAlchemy
    would open a transaction, Alembic would then leave the commit to the caller, and
    `alembic upgrade` from the command line would silently roll the migration back.
    """
    owned: frozenset[str] | None = None

    def include_object(
        obj: SchemaItem,
        name: str | None,
        type_: str,
        reflected: bool,
        compare_to: SchemaItem | None,
    ) -> bool:
        nonlocal owned
        if type_ == "table" and reflected and compare_to is None:
            if owned is None:
                owned = extension_tables(connection) if connection is not None else frozenset()
            if name in owned:
                return False
        # GeoAlchemy2's alembic helpers ship without type hints.
        keep = alembic_helpers.include_object(  # type: ignore[no-untyped-call]
            obj, name, type_, reflected, compare_to
        )
        return bool(keep)

    return include_object
