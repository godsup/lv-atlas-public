"""Shared by migrations/env.py and the migration tests."""

from geoalchemy2 import alembic_helpers
from sqlalchemy.sql.schema import SchemaItem

# PostGIS creates these itself. Without this filter, autogenerate would try to drop them.
POSTGIS_OWNED_TABLES = frozenset({"spatial_ref_sys"})


def include_object(
    obj: SchemaItem,
    name: str | None,
    type_: str,
    reflected: bool,
    compare_to: SchemaItem | None,
) -> bool:
    if type_ == "table" and name in POSTGIS_OWNED_TABLES:
        return False
    # GeoAlchemy2's alembic helpers ship without type hints.
    keep = alembic_helpers.include_object(  # type: ignore[no-untyped-call]
        obj, name, type_, reflected, compare_to
    )
    return bool(keep)
