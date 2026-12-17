"""Пользователи и их роли.

role — основная роль (по ней открывается панель после входа);
user_roles — дополнительные роли (мульти-роль: «Администратор + Бухгалтер»).
"""

import uuid
from datetime import datetime
from typing import Optional

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, false
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, IdMixin, TimestampMixin
from app.modules.branches.models import Branch

# Роли платформы — как в core/auth/roles.ts фронтенда
ROLES = (
    "super_admin",
    "director",
    "administrator",
    "mentor",
    "student",
    "accountant",
    "cleaner",
    "sales",
    "partner",
)


class User(IdMixin, TimestampMixin, Base):
    __tablename__ = "users"

    # сотрудник входит по почте/логину, ученик — по телефону
    email: Mapped[str | None] = mapped_column(String(120), unique=True, index=True)
    phone: Mapped[str | None] = mapped_column(String(20), index=True)
    phone2: Mapped[str | None] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(120))
    first_name: Mapped[str | None] = mapped_column(String(60))
    last_name: Mapped[str | None] = mapped_column(String(60))
    # где лежат фото паспорта (не ссылка: наружу паспорт не отдаём)
    passport_front: Mapped[str | None] = mapped_column(String(255))
    passport_back: Mapped[str | None] = mapped_column(String(255))
    last_active_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    password_hash: Mapped[str] = mapped_column(String(100))
    role: Mapped[str] = mapped_column(String(20), index=True)
    # у SuperAdmin и партнёра филиала нет
    branch_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("branches.id", ondelete="RESTRICT"), index=True
    )
    # группа ученика (у сотрудников — пусто)
    group_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("groups.id", ondelete="SET NULL"), index=True
    )
    is_blocked: Mapped[bool] = mapped_column(Boolean, default=False)
    avatar_url: Mapped[str | None] = mapped_column(String(500))
    language: Mapped[str] = mapped_column(String(2), default="ru")
    theme: Mapped[str] = mapped_column(String(5), default="light")
    xp: Mapped[int] = mapped_column(Integer, default=0)
    # ментор может добавлять модули и уроки в курс своей группы (доступ даёт директор)
    can_create_lessons: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    # выключенные разделы, например ["director.statistics"]
    denied_sections: Mapped[list[str]] = mapped_column(JSON, default=list)

    branch: Mapped[Branch | None] = relationship(lazy="selectin")
    # модель Group — в модуле groups (строкой, чтобы не было циклического импорта).
    # Между users и groups две связи (группа ученика и ментор группы),
    # поэтому явно говорим: группа ученика — по колонке group_id
    group: Mapped[Optional["Group"]] = relationship(  # noqa: F821, UP045
        "Group", foreign_keys=[group_id], lazy="selectin"
    )
    extra_roles: Mapped[list["UserRole"]] = relationship(
        back_populates="user", cascade="all, delete-orphan", lazy="selectin"
    )

    @property
    def all_roles(self) -> list[str]:
        """Основная роль первой, потом дополнительные."""
        extra = [r.role for r in self.extra_roles if r.role != self.role]
        return [self.role, *extra]


class UserRole(Base):
    __tablename__ = "user_roles"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    role: Mapped[str] = mapped_column(String(20), primary_key=True)

    user: Mapped[User] = relationship(back_populates="extra_roles")
