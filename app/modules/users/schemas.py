"""Схемы пользователя: что уходит на фронтенд (camelCase, как User в models.ts)."""

import re
import uuid
from datetime import datetime

from pydantic import EmailStr, Field, field_validator

from app.core.responses import CamelModel
from app.modules.users.models import User


def check_password_rules(value: str) -> str:
    """Пароль: минимум 8 символов, одна цифра, не длиннее 72 байт (предел bcrypt)."""
    if len(value) < 8:
        raise ValueError("Минимум 8 символов")
    if len(value.encode()) > 72:
        raise ValueError("Слишком длинный пароль (не больше 72 байт, это около 36 русских букв)")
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
    # функции филиала; None — всё включено (пустой список значил бы «всё выключено»)
    branch_features: list[str] | None = None
    # ментор: может добавлять модули и уроки (доступ даёт директор)
    can_create_lessons: bool = False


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
        branch_features=user.branch.features if user.branch else None,
        can_create_lessons=bool(user.can_create_lessons),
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
    # вход временно заблокирован после неверных паролей (до этого времени); None — блока нет
    can_create_lessons: bool = False
    login_locked_until: datetime | None = None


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
        group_id=user.group_id,
        group_name=user.group.name if user.group else None,
        xp=user.xp,
        last_active_at=user.last_active_at or user.created_at,
        created_at=user.created_at,
        is_blocked=user.is_blocked,
        roles=user.all_roles,
        denied_sections=user.denied_sections or [],
        can_create_lessons=bool(user.can_create_lessons),
    )


# ---------- Управление пользователями (директор и SuperAdmin) ----------
PHONE_RE = re.compile(r"^\+?[\d\s()-]{9,20}$")
LOGIN_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{2,29}$")
HTML_RE = re.compile(r"<[^>]*>")


def check_no_html(value: str | None) -> str | None:
    if value and HTML_RE.search(value):
        raise ValueError("HTML-теги нельзя")
    return value.strip() if value else value


def check_phone(value: str | None) -> str | None:
    if value and not PHONE_RE.match(value):
        raise ValueError("Неверный номер телефона")
    return value or None


def check_login(value: str | None) -> str | None:
    if value is None:
        return None
    value = value.strip().lower()
    if not LOGIN_RE.match(value):
        raise ValueError("Логин: латиница, цифры, точка, дефис, 3–30 символов")
    return value


class UserCreateIn(CamelModel):
    """POST /director/users — директор добавляет сотрудника или ученика своего филиала.

    Сотрудник входит по логину (login@donish.tj), ученик — по телефону.
    """

    name: str = Field(min_length=2, max_length=120)
    phone: str = Field(min_length=9, max_length=20)
    role: str
    # группа ученика (необязательно); фронтенд может прислать пустую строку
    group_id: str | None = None
    login: str | None = None
    password: str

    no_html = field_validator("name")(check_no_html)
    phone_ok = field_validator("phone")(check_phone)
    login_ok = field_validator("login")(check_login)
    check_password = field_validator("password")(check_password_rules)


class PersonUpdateIn(CamelModel):
    """PATCH /director/users/{id} и /superadmin/users/{id} — ФИО, телефоны, новый пароль."""

    name: str | None = Field(None, min_length=2, max_length=120)
    first_name: str | None = Field(None, max_length=60)
    last_name: str | None = Field(None, max_length=60)
    phone: str | None = None
    phone2: str | None = None
    password: str | None = None

    no_html = field_validator("name", "first_name", "last_name")(check_no_html)
    phone_ok = field_validator("phone", "phone2")(check_phone)

    @field_validator("password")
    @classmethod
    def check_password(cls, value: str | None) -> str | None:
        return check_password_rules(value) if value else None


class AccessIn(CamelModel):
    """PATCH .../users/{id}/access — роли сотрудника и выключенные разделы."""

    roles: list[str] = []
    denied_sections: list[str] = Field(default_factory=list, max_length=100)


class UserCard(CamelModel):
    """GET /director/users/{id} — карточка: человек и его группы."""

    user: UserListItem
    groups: list[dict] = []
