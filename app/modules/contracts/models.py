"""Договоры сотрудников (этап 9).

Шаблон — текст с полями {{fullName}}, {{branch}}… для роли (директор, администратор, ментор).
Договор — шаблон, заполненный данными человека в момент создания аккаунта. Потом шаблон
можно менять — уже выданные договоры не меняются (это документ).
"""

import uuid

from sqlalchemy import ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, IdMixin, TimestampMixin


class ContractTemplate(IdMixin, TimestampMixin, Base):
    __tablename__ = "contract_templates"

    role: Mapped[str] = mapped_column(String(20), unique=True)
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    updated_by: Mapped[str] = mapped_column(String(120), default="Система")


class Contract(IdMixin, TimestampMixin, Base):
    __tablename__ = "contracts"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    user_name: Mapped[str] = mapped_column(String(120))
    role: Mapped[str] = mapped_column(String(20), index=True)
    branch_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("branches.id", ondelete="SET NULL"), index=True)
    branch_name: Mapped[str | None] = mapped_column(String(150))
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
