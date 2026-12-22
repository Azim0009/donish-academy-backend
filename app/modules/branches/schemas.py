"""Схемы филиала: что приходит с формы и что уходит на фронтенд (Branch в models.ts)."""

import uuid
from datetime import datetime

from pydantic import EmailStr, Field, field_validator

from app.core.responses import CamelModel
from app.core.storage import IMAGE_FIELD_MAX
from app.modules.audit.schemas import AuditLogOut
from app.modules.users.schemas import (
    UserListItem,
    check_login,
    check_no_html,
    check_password_rules,
    check_phone,
)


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
    photo_url: str | None = Field(None, max_length=IMAGE_FIELD_MAX)
    features: list[str] | None = None
    # точка на карте; оба поля вместе или ни одного
    latitude: float | None = Field(None, ge=-90, le=90)
    longitude: float | None = Field(None, ge=-180, le=180)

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
    latitude: float | None = None
    longitude: float | None = None
    created_at: datetime
    director_name: str | None
    students_count: int
    mentors_count: int
    groups_count: int = 0
    completion_rate: int = 0
    courses_count: int = 0


class BranchDetail(CamelModel):
    branch: BranchOut
    directors: list[UserListItem]
    # рост учеников по неделям
    growth: list[dict] = []
    audit: list[AuditLogOut] = []


class DirectorIn(CamelModel):
    """POST /superadmin/branches/{id}/directors — SuperAdmin создаёт директора филиала."""

    name: str = Field(min_length=2, max_length=120)
    first_name: str = Field(min_length=1, max_length=60)
    last_name: str = Field(min_length=1, max_length=60)
    phone: str = Field(min_length=9, max_length=20)
    phone2: str | None = None
    # фото паспорта — data URL картинки (до 5 МБ)
    passport_front: str = Field(max_length=IMAGE_FIELD_MAX)
    passport_back: str = Field(max_length=IMAGE_FIELD_MAX)
    login: str
    password: str
    roles: list[str] = []
    denied_sections: list[str] = []

    no_html = field_validator("name", "first_name", "last_name")(check_no_html)
    phone_ok = field_validator("phone", "phone2")(check_phone)
    check_password = field_validator("password")(check_password_rules)
    login_ok = field_validator("login")(check_login)
