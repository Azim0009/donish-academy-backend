"""Этап 9: партнёры (курсы, модули, уроки, заявки) и вопросы AI-ментору

Revision ID: 0018
Revises: 0017
Create Date: 2026-12-10
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0018"
down_revision: str | None = "0017"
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
        "partners", *_base("partners"),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(30), nullable=False),
        sa.Column("specialty", sa.String(120), nullable=False),
        sa.Column("bio", sa.Text(), nullable=False),
        sa.Column("share_percent", sa.Integer(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("clicks", sa.Integer(), nullable=False),
        _fk("partners", "user_id", "users", "CASCADE"),
        sa.UniqueConstraint("user_id", name=op.f("uq_partners_user_id")),
        sa.UniqueConstraint("code", name=op.f("uq_partners_code")),
    )
    op.create_table(
        "partner_courses", *_base("partner_courses"),
        sa.Column("partner_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(150), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("level", sa.String(14), nullable=False),
        sa.Column("format", sa.String(8), nullable=False),
        sa.Column("price_monthly", sa.Integer(), nullable=False),
        sa.Column("duration_months", sa.Integer(), nullable=False),
        sa.Column("lessons_count", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        _fk("partner_courses", "partner_id", "partners", "CASCADE"),
    )
    op.create_index(op.f("ix_partner_courses_partner_id"), "partner_courses", ["partner_id"])
    op.create_table(
        "partner_modules", *_base("partner_modules"),
        sa.Column("course_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(150), nullable=False),
        sa.Column("description", sa.String(500), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        _fk("partner_modules", "course_id", "partner_courses", "CASCADE"),
    )
    op.create_index(op.f("ix_partner_modules_course_id"), "partner_modules", ["course_id"])
    op.create_table(
        "partner_lessons", *_base("partner_lessons"),
        sa.Column("module_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(150), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("duration_minutes", sa.Integer(), nullable=False),
        sa.Column("theory_content", sa.Text(), nullable=False),
        sa.Column("video_url", sa.String(500), nullable=False),
        sa.Column("example_code", sa.JSON(), nullable=False),
        sa.Column("exercise", sa.JSON(), nullable=True),
        sa.Column("quiz", sa.JSON(), nullable=False),
        _fk("partner_lessons", "module_id", "partner_modules", "CASCADE"),
    )
    op.create_index(op.f("ix_partner_lessons_module_id"), "partner_lessons", ["module_id"])
    op.create_table(
        "partner_students", *_base("partner_students"),
        sa.Column("partner_id", sa.Uuid(), nullable=False),
        sa.Column("course_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("phone", sa.String(20), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        _fk("partner_students", "partner_id", "partners", "CASCADE"),
        _fk("partner_students", "course_id", "partner_courses", "CASCADE"),
    )
    op.create_index(op.f("ix_partner_students_partner_id"), "partner_students", ["partner_id"])
    op.create_index(op.f("ix_partner_students_course_id"), "partner_students", ["course_id"])
    op.create_table(
        "ai_questions", *_base("ai_questions"),
        sa.Column("student_id", sa.Uuid(), nullable=False),
        sa.Column("group_id", sa.Uuid(), nullable=True),
        sa.Column("lesson_title", sa.String(200), nullable=True),
        sa.Column("question", sa.String(1000), nullable=False),
        sa.Column("answer", sa.Text(), nullable=False),
        _fk("ai_questions", "student_id", "users", "CASCADE"),
        _fk("ai_questions", "group_id", "groups", "SET NULL"),
    )
    op.create_index(op.f("ix_ai_questions_student_id"), "ai_questions", ["student_id"])
    op.create_index(op.f("ix_ai_questions_group_id"), "ai_questions", ["group_id"])


def downgrade() -> None:
    for t in ("ai_questions", "partner_students", "partner_lessons", "partner_modules", "partner_courses", "partners"):
        op.drop_table(t)
