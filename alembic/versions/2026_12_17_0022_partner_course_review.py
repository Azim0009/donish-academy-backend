"""Проверка курсов партнёра: комментарий при возврате (статусы draft/pending/returned/published)

Revision ID: 0022
Revises: 0021
Create Date: 2026-12-17
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0022"
down_revision: str | None = "0021"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("partner_courses", sa.Column("review_comment", sa.Text(), nullable=False, server_default=""))


def downgrade() -> None:
    op.drop_column("partner_courses", "review_comment")
