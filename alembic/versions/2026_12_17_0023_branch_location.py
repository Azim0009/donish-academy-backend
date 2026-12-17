"""Точка филиала на карте: широта и долгота

Revision ID: 0023
Revises: 0022
Create Date: 2026-12-17
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0023"
down_revision: str | None = "0022"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("branches", sa.Column("latitude", sa.Float(), nullable=True))
    op.add_column("branches", sa.Column("longitude", sa.Float(), nullable=True))


def downgrade() -> None:
    op.drop_column("branches", "longitude")
    op.drop_column("branches", "latitude")
