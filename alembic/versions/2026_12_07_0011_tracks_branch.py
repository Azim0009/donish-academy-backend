"""Курс принадлежит филиалу

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-07

Курсы разных филиалов не связаны. Уже созданные курсы получают филиал:
1) филиал группы, которая идёт по курсу;
2) иначе филиал директора, который создал курс (из журнала аудита);
3) иначе самый первый филиал (Душанбе).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("tracks", sa.Column("branch_id", sa.Uuid(), nullable=True))
    op.execute(
        """
        UPDATE tracks t SET branch_id = (
            SELECT g.branch_id FROM groups g WHERE g.track_id = t.id ORDER BY g.created_at LIMIT 1
        ) WHERE t.branch_id IS NULL
        """
    )
    op.execute(
        """
        UPDATE tracks t SET branch_id = (
            SELECT a.branch_id FROM audit_logs a
            WHERE a.entity_type = 'Track' AND a.action = 'Create'
              AND a.entity_id = t.id AND a.branch_id IS NOT NULL
            ORDER BY a.created_at LIMIT 1
        ) WHERE t.branch_id IS NULL
        """
    )
    op.execute(
        """
        UPDATE tracks SET branch_id = (SELECT id FROM branches ORDER BY created_at LIMIT 1)
        WHERE branch_id IS NULL
        """
    )
    op.alter_column("tracks", "branch_id", nullable=False)
    op.create_foreign_key(
        op.f("fk_tracks_branch_id_branches"), "tracks", "branches", ["branch_id"], ["id"], ondelete="RESTRICT"
    )
    op.create_index(op.f("ix_tracks_branch_id"), "tracks", ["branch_id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_tracks_branch_id"), table_name="tracks")
    op.drop_constraint(op.f("fk_tracks_branch_id_branches"), "tracks", type_="foreignkey")
    op.drop_column("tracks", "branch_id")
