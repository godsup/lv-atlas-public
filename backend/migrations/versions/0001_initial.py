"""Enable PostGIS and add the worker heartbeat table.

Revision ID: 0001
Revises:
Create Date: 2026-11-18
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # The postgis/postgis image already enables PostGIS in its default database. Doing it
    # here as well makes the migration work on any Postgres that has PostGIS installed.
    op.execute("CREATE EXTENSION IF NOT EXISTS postgis")
    op.create_table(
        "worker_heartbeat",
        sa.Column("worker_name", sa.String(length=100), nullable=False),
        sa.Column(
            "seen_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("worker_name", name=op.f("pk_worker_heartbeat")),
    )


def downgrade() -> None:
    op.drop_table("worker_heartbeat")
    # PostGIS stays installed: dropping it would destroy any other spatial data.
