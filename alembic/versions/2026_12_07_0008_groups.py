"""Группы и группа ученика

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-07
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "groups",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("branch_id", sa.Uuid(), nullable=False),
        sa.Column("track_id", sa.Uuid(), nullable=False),
        sa.Column("mentor_id", sa.Uuid(), nullable=True),
        sa.Column("name", sa.String(60), nullable=False),
        sa.Column("schedule", sa.String(120), nullable=False),
        sa.Column("format", sa.String(10), nullable=False),
        sa.Column("room", sa.String(150), nullable=True),
        sa.Column("capacity", sa.Integer(), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("ai_mentor", sa.Boolean(), nullable=False),
        sa.Column("ai_hints_only", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["branch_id"], ["branches.id"], name=op.f("fk_groups_branch_id_branches"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["track_id"], ["tracks.id"], name=op.f("fk_groups_track_id_tracks"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["mentor_id"], ["users.id"], name=op.f("fk_groups_mentor_id_users"), ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_groups")),
    )
    op.create_index(op.f("ix_groups_branch_id"), "groups", ["branch_id"])
    op.create_index(op.f("ix_groups_track_id"), "groups", ["track_id"])
    op.create_index(op.f("ix_groups_mentor_id"), "groups", ["mentor_id"])

    op.add_column("users", sa.Column("group_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        op.f("fk_users_group_id_groups"), "users", "groups", ["group_id"], ["id"], ondelete="SET NULL"
    )
    op.create_index(op.f("ix_users_group_id"), "users", ["group_id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_users_group_id"), table_name="users")
    op.drop_constraint(op.f("fk_users_group_id_groups"), "users", type_="foreignkey")
    op.drop_column("users", "group_id")
    op.drop_table("groups")
