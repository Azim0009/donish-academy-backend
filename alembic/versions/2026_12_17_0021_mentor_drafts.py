"""Черновики ментора: новые модули и уроки, правки уроков — до одобрения директора

Revision ID: 0021
Revises: 0020
Create Date: 2026-12-17
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0021"
down_revision: str | None = "0020"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _base(table: str) -> list:
    return [
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
    ]


def _fk(table: str, col: str, ref: str, ondelete: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint([col], [f"{ref}.id"], name=op.f(f"fk_{table}_{col}_{ref}"), ondelete=ondelete)


def upgrade() -> None:
    op.create_table(
        "module_drafts", *_base("module_drafts"),
        sa.Column("track_id", sa.Uuid(), nullable=False),
        sa.Column("author_id", sa.Uuid(), nullable=True),
        sa.Column("title", sa.String(150), nullable=False),
        sa.Column("description", sa.String(500), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("comment", sa.Text(), nullable=False),
        _fk("module_drafts", "track_id", "tracks", "CASCADE"),
        _fk("module_drafts", "author_id", "users", "SET NULL"),
    )
    op.create_index(op.f("ix_module_drafts_track_id"), "module_drafts", ["track_id"])
    op.create_table(
        "lesson_drafts", *_base("lesson_drafts"),
        sa.Column("track_id", sa.Uuid(), nullable=False),
        sa.Column("author_id", sa.Uuid(), nullable=True),
        sa.Column("lesson_id", sa.Uuid(), nullable=True),
        sa.Column("module_id", sa.Uuid(), nullable=True),
        sa.Column("draft_module_id", sa.Uuid(), nullable=True),
        sa.Column("title", sa.String(150), nullable=False),
        sa.Column("duration_minutes", sa.Integer(), nullable=False),
        sa.Column("theory_content", sa.Text(), nullable=False),
        sa.Column("video_url", sa.String(500), nullable=False),
        sa.Column("example_code", sa.JSON(), nullable=False),
        sa.Column("exercise", sa.JSON(), nullable=True),
        sa.Column("quiz", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("comment", sa.Text(), nullable=False),
        _fk("lesson_drafts", "track_id", "tracks", "CASCADE"),
        _fk("lesson_drafts", "author_id", "users", "SET NULL"),
        _fk("lesson_drafts", "lesson_id", "lessons", "CASCADE"),
        _fk("lesson_drafts", "module_id", "course_modules", "CASCADE"),
        _fk("lesson_drafts", "draft_module_id", "module_drafts", "CASCADE"),
        sa.UniqueConstraint("lesson_id", name=op.f("uq_lesson_drafts_lesson_id")),
    )
    op.create_index(op.f("ix_lesson_drafts_track_id"), "lesson_drafts", ["track_id"])


def downgrade() -> None:
    op.drop_table("lesson_drafts")
    op.drop_table("module_drafts")
