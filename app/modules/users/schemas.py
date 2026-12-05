"""Схемы пользователя: что уходит на фронтенд (camelCase, как User в models.ts)."""

import re
import uuid
from datetime import datetime

from pydantic import EmailStr, Field, field_validator

from app.core.responses import CamelModel
from app.modules.users.models import User


def check_password_rules(value: str) -> str:
    """Пароль: минимум 8 символов и минимум одна цифра (ТЗ, как в schemas.ts фронтенда)."""
    if len(value) < 8:
        raise ValueError("Минимум 8 символов")
    if not re.search(r"\d", value):
        raise ValueError("Нужна хотя бы одна цифра")
    return value


class UserOut(CamelModel):
    id: uuid.UUID
    email: str | None
    name: str
    role: str
    branch_id: uuid.UUID | None
    branch_name: str | None = None
    avatar_url: str | None
    level: int
    xp: int
    language: str
    theme: str
    created_at: datetime
    is_blocked: bool
    roles: list[str]
    denied_sections: list[str]
    branch_features: list[str] = []


def to_user_out(user: User) -> UserOut:
    return UserOut(
        id=user.id,
        email=user.email,
        name=user.name,
        role=user.role,
        branch_id=user.branch_id,
        branch_name=user.branch.name if user.branch else None,
        avatar_url=user.avatar_url,
        level=user.xp // 300 + 1,
        xp=user.xp,
        language=user.language,
        theme=user.theme,
        created_at=user.created_at,
        is_blocked=user.is_blocked,
        roles=user.all_roles,
        denied_sections=user.denied_sections or [],
    )


class ProfileUpdate(CamelModel):
    """PATCH /users/me. Смена почты (= логина) требует текущий пароль."""

    name: str | None = Field(None, min_length=2, max_length=120)
    email: EmailStr | None = None
    language: str | None = Field(None, pattern="^(ru|tg|en)$")
    theme: str | None = Field(None, pattern="^(light|dark)$")
    current_password: str | None = None


class PasswordChange(CamelModel):
    """PATCH /users/me/password"""

    current: str = Field(min_length=1)
    password: str

    check_password = field_validator("password")(check_password_rules)


class UserListItem(CamelModel):
    """Пользователь в списках панелей (как UserListItem в models.ts). Паспорт наружу не отдаём."""

    id: uuid.UUID
    name: str
    first_name: str | None
    last_name: str | None
    email: str | None
    phone: str | None
    phone2: str | None
    role: str
    branch_id: uuid.UUID | None
    branch_name: str | None
    # группы и прогресс появятся на этапе 4
    group_id: uuid.UUID | None = None
    group_name: str | None = None
    progress: int = 0
    xp: int
    groups_count: int = 0
    students_count: int = 0
    last_active_at: datetime
    created_at: datetime
    is_blocked: bool
    roles: list[str]
    denied_sections: list[str]


def to_list_item(user: User) -> UserListItem:
    return UserListItem(
        id=user.id,
        name=user.name,
        first_name=user.first_name,
        last_name=user.last_name,
        email=user.email,
        phone=user.phone,
        phone2=user.phone2,
        role=user.role,
        branch_id=user.branch_id,
        branch_name=user.branch.name if user.branch else None,
        xp=user.xp,
        last_active_at=user.last_active_at or user.created_at,
        created_at=user.created_at,
        is_blocked=user.is_blocked,
        roles=user.all_roles,
        denied_sections=user.denied_sections or [],
    )
