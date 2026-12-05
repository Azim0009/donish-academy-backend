"""Таблица филиалов (поля как Branch в models.ts фронтенда)."""

from sqlalchemy import JSON, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, IdMixin, TimestampMixin

# draft — черновик, active — работает, suspended — приостановлен, archived — в архиве
BRANCH_STATUSES = ("draft", "active", "suspended", "archived")


class Branch(IdMixin, TimestampMixin, Base):
    __tablename__ = "branches"

    name: Mapped[str] = mapped_column(String(150))
    status: Mapped[str] = mapped_column(String(20), default="draft")
    address: Mapped[str] = mapped_column(String(255), default="")
    phone: Mapped[str] = mapped_column(String(40), default="")
    phone2: Mapped[str | None] = mapped_column(String(40))
    email: Mapped[str] = mapped_column(String(120), default="")
    time_zone: Mapped[str] = mapped_column(String(40), default="Asia/Dushanbe")
    description: Mapped[str] = mapped_column(String(500), default="")
    photo_url: Mapped[str | None] = mapped_column(String(500))
    # включённые функции филиала; None — всё включено
    features: Mapped[list[str] | None] = mapped_column(JSON)
