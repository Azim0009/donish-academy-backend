"""Филиалы: все поля из контракта фронтенда; у пользователя — ФИО, второй телефон, паспорт

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-05
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # --- филиалы ---
    op.alter_column("branches", "name", type_=sa.String(150))
    op.add_column("branches", sa.Column("code", sa.String(5), nullable=True))
    # у уже созданных филиалов кода нет — даём временный из id (потом можно изменить)
    op.execute(
        "UPDATE branches SET code = upper(substr(replace(id::text, '-', ''), 1, 5)) "
        "WHERE code IS NULL"
    )
    op.alter_column("branches", "code", nullable=False)
    op.create_unique_constraint(op.f("uq_branches_code"), "branches", ["code"])

    # старые статусы → новые
    op.execute("UPDATE branches SET status = 'suspended' WHERE status = 'paused'")
    op.execute("UPDATE branches SET status = 'archived' WHERE status = 'closed'")

    op.add_column("branches", sa.Column("phone2", sa.String(40), nullable=True))
    op.add_column(
        "branches", sa.Column("email", sa.String(120), nullable=False, server_default="")
    )
    op.add_column(
        "branches",
        sa.Column("time_zone", sa.String(40), nullable=False, server_default="Asia/Dushanbe"),
    )
    op.add_column(
        "branches", sa.Column("description", sa.String(500), nullable=False, server_default="")
    )
    op.add_column("branches", sa.Column("photo_url", sa.String(500), nullable=True))
    op.add_column("branches", sa.Column("features", sa.JSON(), nullable=True))
    # город во фронтенде не используется
    op.drop_column("branches", "city")

    # --- пользователи ---
    op.add_column("users", sa.Column("phone2", sa.String(20), nullable=True))
    op.add_column("users", sa.Column("first_name", sa.String(60), nullable=True))
    op.add_column("users", sa.Column("last_name", sa.String(60), nullable=True))
    op.add_column("users", sa.Column("passport_front", sa.String(255), nullable=True))
    op.add_column("users", sa.Column("passport_back", sa.String(255), nullable=True))
    op.add_column(
        "users", sa.Column("last_active_at", sa.DateTime(timezone=True), nullable=True)
    )


def downgrade() -> None:
    for col in ("last_active_at", "passport_back", "passport_front", "last_name", "first_name", "phone2"):
        op.drop_column("users", col)

    op.add_column(
        "branches", sa.Column("city", sa.String(80), nullable=False, server_default="")
    )
    for col in ("features", "photo_url", "description", "time_zone", "email", "phone2"):
        op.drop_column("branches", col)
    op.execute("UPDATE branches SET status = 'paused' WHERE status = 'suspended'")
    op.execute("UPDATE branches SET status = 'closed' WHERE status = 'archived'")
    op.drop_constraint(op.f("uq_branches_code"), "branches", type_="unique")
    op.drop_column("branches", "code")
    op.alter_column("branches", "name", type_=sa.String(120))
