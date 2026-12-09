"""Этап 5: работы учеников, баллы недель, доп. экзамены

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _times() -> list[sa.Column]:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    ]


def _fk(table: str, col: str, ref: str, ondelete: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint([col], [f"{ref}.id"], name=op.f(f"fk_{table}_{col}_{ref}"), ondelete=ondelete)


def upgrade() -> None:
    op.create_table(
        "submissions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("lesson_id", sa.Uuid(), nullable=False),
        sa.Column("group_id", sa.Uuid(), nullable=True),
        sa.Column("code", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("feedback", sa.Text(), nullable=True),
        sa.Column("attempt", sa.SmallInteger(), nullable=False),
        sa.Column("reviewed_by_id", sa.Uuid(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        *_times(),
        _fk("submissions", "user_id", "users", "CASCADE"),
        _fk("submissions", "lesson_id", "lessons", "CASCADE"),
        _fk("submissions", "group_id", "groups", "SET NULL"),
        _fk("submissions", "reviewed_by_id", "users", "SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_submissions")),
    )
    for col in ("user_id", "lesson_id", "group_id", "status"):
        op.create_index(op.f(f"ix_submissions_{col}"), "submissions", [col])

    score_cols = [sa.Column(k, sa.SmallInteger(), nullable=True) for k in ("a1", "a2", "a3", "h1", "h2", "h3", "bonus", "exam")]
    op.create_table(
        "week_scores",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("student_id", sa.Uuid(), nullable=False),
        sa.Column("month", sa.SmallInteger(), nullable=False),
        sa.Column("week", sa.SmallInteger(), nullable=False),
        *score_cols,
        *_times(),
        _fk("week_scores", "student_id", "users", "CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_week_scores")),
        sa.UniqueConstraint("student_id", "month", "week", name=op.f("uq_week_scores_student_id")),
    )
    op.create_index(op.f("ix_week_scores_student_id"), "week_scores", ["student_id"])

    op.create_table(
        "extra_exams",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("student_id", sa.Uuid(), nullable=False),
        sa.Column("month", sa.SmallInteger(), nullable=False),
        sa.Column("passed", sa.Boolean(), nullable=False),
        *_times(),
        _fk("extra_exams", "student_id", "users", "CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_extra_exams")),
        sa.UniqueConstraint("student_id", "month", name=op.f("uq_extra_exams_student_id")),
    )
    op.create_index(op.f("ix_extra_exams_student_id"), "extra_exams", ["student_id"])


def downgrade() -> None:
    op.drop_table("extra_exams")
    op.drop_table("week_scores")
    op.drop_table("submissions")
