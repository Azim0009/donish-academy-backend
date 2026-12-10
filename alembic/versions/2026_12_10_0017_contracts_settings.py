"""Этап 9: договоры сотрудников и настройки платформы

Revision ID: 0017
Revises: 0016
Create Date: 2026-12-10

Уже созданным директорам, администраторам и менторам договоры выдаются сразу
(по шаблонам по умолчанию) — данные CRM не меняются, только добавляются договоры.
"""

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

from app.modules.contracts.templates import DEFAULT_TEMPLATES, fill, person_data

revision: str = "0017"
down_revision: str | None = "0016"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _times() -> list[sa.Column]:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    ]


def upgrade() -> None:
    templates = op.create_table(
        "contract_templates",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("updated_by", sa.String(120), nullable=False),
        *_times(),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_contract_templates")),
        sa.UniqueConstraint("role", name=op.f("uq_contract_templates_role")),
    )
    contracts = op.create_table(
        "contracts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("user_name", sa.String(120), nullable=False),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("branch_id", sa.Uuid(), nullable=True),
        sa.Column("branch_name", sa.String(150), nullable=True),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        *_times(),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_contracts_user_id_users"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["branch_id"], ["branches.id"], name=op.f("fk_contracts_branch_id_branches"), ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_contracts")),
        sa.UniqueConstraint("user_id", name=op.f("uq_contracts_user_id")),
    )
    op.create_index(op.f("ix_contracts_role"), "contracts", ["role"])
    op.create_index(op.f("ix_contracts_branch_id"), "contracts", ["branch_id"])
    op.create_table(
        "platform_settings",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("data", sa.JSON(), nullable=False),
        *_times(),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_platform_settings")),
    )

    now = datetime.now(UTC)
    op.bulk_insert(templates, [
        {"id": uuid.uuid4(), "role": role, "title": title, "body": body, "updated_by": "Система",
         "created_at": now, "updated_at": now}
        for role, (title, body) in DEFAULT_TEMPLATES.items()
    ])

    # договоры уже существующим сотрудникам
    rows = op.get_bind().execute(sa.text(
        """
        SELECT u.id, u.name, u.first_name, u.last_name, u.role, u.phone, u.email, u.created_at,
               u.branch_id, b.name AS branch_name, b.address AS branch_address
        FROM users u LEFT JOIN branches b ON b.id = u.branch_id
        WHERE u.role IN ('director', 'administrator', 'mentor')
        """
    )).mappings().all()
    op.bulk_insert(contracts, [
        {
            "id": uuid.uuid4(), "user_id": r["id"], "user_name": r["name"], "role": r["role"],
            "branch_id": r["branch_id"], "branch_name": r["branch_name"],
            "title": DEFAULT_TEMPLATES[r["role"]][0],
            "body": fill(DEFAULT_TEMPLATES[r["role"]][1], person_data(
                name=r["name"], first_name=r["first_name"], last_name=r["last_name"], role=r["role"],
                phone=r["phone"], login=r["email"], branch_name=r["branch_name"],
                branch_address=r["branch_address"], created=r["created_at"].date(),
            )),
            "created_at": now, "updated_at": now,
        }
        for r in rows
    ])


def downgrade() -> None:
    op.drop_table("platform_settings")
    op.drop_table("contracts")
    op.drop_table("contract_templates")
