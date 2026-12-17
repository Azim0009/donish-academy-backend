"""Доступ ментора к созданию уроков (даёт директор)

Revision ID: 0020
Revises: 0019
Create Date: 2026-12-17
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0020"
down_revision: str | None = "0019"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # у всех, кто уже есть, — «нет»; данные не меняются
    op.add_column(
        "users",
        sa.Column("can_create_lessons", sa.Boolean(), server_default=sa.false(), nullable=False),
    )


def downgrade() -> None:
    op.drop_column("users", "can_create_lessons")
