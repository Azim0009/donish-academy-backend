"""Этап 8: журнал расходов, отчёты бухгалтера, инвентаризация

Revision ID: 0015
Revises: 0014
Create Date: 2026-12-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0015"
down_revision: str | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _times() -> list[sa.Column]:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    ]


def _branch(table: str) -> list:
    return [
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("branch_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["branch_id"], ["branches.id"], name=op.f(f"fk_{table}_branch_id_branches"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
    ]


def upgrade() -> None:
    op.create_table(
        "expense_entries",
        *_branch("expense_entries"),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("category", sa.String(12), nullable=False),
        sa.Column("amount", sa.Integer(), nullable=False),
        sa.Column("employee_id", sa.Uuid(), nullable=True),
        sa.Column("employee_name", sa.String(120), nullable=True),
        sa.Column("employee_role", sa.String(20), nullable=True),
        sa.Column("description", sa.String(300), nullable=False),
        sa.Column("method", sa.String(10), nullable=False),
        sa.Column("created_by", sa.String(120), nullable=False),
        *_times(),
        sa.ForeignKeyConstraint(["employee_id"], ["users.id"], name=op.f("fk_expense_entries_employee_id_users"), ondelete="SET NULL"),
    )
    op.create_index(op.f("ix_expense_entries_branch_id"), "expense_entries", ["branch_id"])
    op.create_index(op.f("ix_expense_entries_date"), "expense_entries", ["date"])

    op.create_table(
        "accountant_reports",
        *_branch("accountant_reports"),
        sa.Column("month", sa.String(7), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("accountant_name", sa.String(120), nullable=False),
        sa.Column("date_from", sa.Date(), nullable=False),
        sa.Column("date_to", sa.Date(), nullable=False),
        sa.Column("income", sa.Integer(), nullable=False),
        sa.Column("payments_count", sa.Integer(), nullable=False),
        sa.Column("expenses", sa.JSON(), nullable=False),
        sa.Column("salaries", sa.JSON(), nullable=False),
        sa.Column("comment", sa.Text(), nullable=False),
        sa.Column("director_comment", sa.Text(), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        *_times(),
    )
    for col in ("branch_id", "month", "status"):
        op.create_index(op.f(f"ix_accountant_reports_{col}"), "accountant_reports", [col])

    op.create_table(
        "inventory_items",
        *_branch("inventory_items"),
        sa.Column("inv_seq", sa.Integer(), nullable=False),
        sa.Column("inv_no", sa.String(12), nullable=False),
        sa.Column("name", sa.String(150), nullable=False),
        sa.Column("category", sa.String(12), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("unit_price", sa.Integer(), nullable=False),
        sa.Column("location", sa.String(150), nullable=False),
        sa.Column("responsible", sa.String(120), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("purchased_at", sa.Date(), nullable=False),
        sa.Column("note", sa.String(500), nullable=False),
        sa.Column("last_check_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_check_found", sa.Boolean(), nullable=True),
        *_times(),
        sa.UniqueConstraint("branch_id", "inv_seq", name=op.f("uq_inventory_items_branch_id")),
    )
    op.create_index(op.f("ix_inventory_items_branch_id"), "inventory_items", ["branch_id"])

    op.create_table(
        "inventory_checks",
        *_branch("inventory_checks"),
        sa.Column("by", sa.String(120), nullable=False),
        sa.Column("total", sa.Integer(), nullable=False),
        sa.Column("found", sa.Integer(), nullable=False),
        sa.Column("missing", sa.JSON(), nullable=False),
        *_times(),
    )
    op.create_index(op.f("ix_inventory_checks_branch_id"), "inventory_checks", ["branch_id"])


def downgrade() -> None:
    for table in ("inventory_checks", "inventory_items", "accountant_reports", "expense_entries"):
        op.drop_table(table)
