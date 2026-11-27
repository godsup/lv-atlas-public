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


def make_include_object(extension_owned: frozenset[str]) -> IncludeObject:
    """Build Alembic's include_object filter.

    A table that exists in the database, has no model, and belongs to an extension is not
    ours to manage: without this, autogenerate would propose dropping it. Tables that do
    have a model are always compared, even if an extension owns a table of the same name.
    """

    def include_object(
        obj: SchemaItem,
        name: str | None,
        type_: str,
        reflected: bool,
        compare_to: SchemaItem | None,
    ) -> bool:
        if type_ == "table" and reflected and compare_to is None and name in extension_owned:
            return False
        # GeoAlchemy2's alembic helpers ship without type hints.
        keep = alembic_helpers.include_object(  # type: ignore[no-untyped-call]
            obj, name, type_, reflected, compare_to
        )
        return bool(keep)

    return include_object
