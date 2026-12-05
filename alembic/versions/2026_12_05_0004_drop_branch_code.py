"""Убираем код филиала — решили, что он не нужен

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-05
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint(op.f("uq_branches_code"), "branches", type_="unique")
    op.drop_column("branches", "code")


def downgrade() -> None:
    op.add_column("branches", sa.Column("code", sa.String(5), nullable=True))
    op.execute(
        "UPDATE branches SET code = upper(substr(replace(id::text, '-', ''), 1, 5))"
    )
    op.alter_column("branches", "code", nullable=False)
    op.create_unique_constraint(op.f("uq_branches_code"), "branches", ["code"])
