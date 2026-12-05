"""Схемы филиала: что приходит с формы и что уходит на фронтенд (Branch в models.ts)."""

import re
import uuid
from datetime import datetime

from pydantic import EmailStr, Field, field_validator

from app.core.responses import CamelModel
from app.modules.users.schemas import UserListItem, check_password_rules

PHONE_RE = re.compile(r"^\+?[\d\s()-]{9,20}$")
LOGIN_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{2,29}$")
HTML_RE = re.compile(r"<[^>]*>")


def check_no_html(value: str) -> str:
    if HTML_RE.search(value):
        raise ValueError("HTML-теги нельзя")
    return value.strip()


def check_phone(value: str | None) -> str | None:
    if value and not PHONE_RE.match(value):
        raise ValueError("Неверный номер телефона")
    return value or None


class BranchIn(CamelModel):
    """POST и PUT /superadmin/branches — те же правила, что в BranchForm.tsx."""

    name: str = Field(min_length=2, max_length=150)
    status: str = Field("draft", pattern="^(draft|active|suspended|archived)$")
    address: str = Field(min_length=3, max_length=255)
    phone: str = Field(min_length=9, max_length=20)
    phone2: str | None = None
    email: EmailStr
    time_zone: str = Field("Asia/Dushanbe", max_length=40)
    description: str = Field("", max_length=500)
    # data URL новой картинки, или ссылка на старую, или null
    photo_url: str | None = None
    features: list[str] | None = None

    no_html = field_validator("name", "address", "description")(check_no_html)
    phone_ok = field_validator("phone", "phone2")(check_phone)


class BranchStatusIn(CamelModel):
    status: str = Field(pattern="^(draft|active|suspended|archived)$")


class BranchOut(CamelModel):
    id: uuid.UUID
    name: str
    status: str
    address: str
    phone: str
    phone2: str | None
    email: str
    time_zone: str
    description: str
    photo_url: str | None
    features: list[str] | None
    created_at: datetime
    director_name: str | None
    students_count: int
    mentors_count: int
    # группы и курсы появятся на этапе 4
    groups_count: int = 0
    completion_rate: int = 0
    courses_count: int = 0


class BranchDetail(CamelModel):
    branch: BranchOut
    directors: list[UserListItem]
    # рост учеников и журнал аудита — на следующих задачах
    growth: list[dict] = []
    audit: list[dict] = []


class DirectorIn(CamelModel):
    """POST /superadmin/branches/{id}/directors — SuperAdmin создаёт директора филиала."""

    name: str = Field(min_length=2, max_length=120)
    first_name: str = Field(min_length=1, max_length=60)
    last_name: str = Field(min_length=1, max_length=60)
    phone: str = Field(min_length=9, max_length=20)
    phone2: str | None = None
    # фото паспорта — data URL картинки (до 5 МБ)
    passport_front: str
    passport_back: str
    login: str
    password: str
    roles: list[str] = []
    denied_sections: list[str] = []

    no_html = field_validator("name", "first_name", "last_name")(check_no_html)
    phone_ok = field_validator("phone", "phone2")(check_phone)
    check_password = field_validator("password")(check_password_rules)

    @field_validator("login")
    @classmethod
    def check_login(cls, value: str) -> str:
        value = value.strip().lower()
        if not LOGIN_RE.match(value):
            raise ValueError("Логин: латиница, цифры, точка, дефис, 3–30 символов")
        return value
