"""Схемы партнёров — как Partner, PartnerCourse, PartnerStudent в models.ts фронтенда."""

import re
import uuid
from datetime import datetime

from pydantic import Field, field_validator

from app.core.responses import CamelModel
from app.modules.learning.schemas import LessonSummary
from app.modules.users.schemas import check_login, check_no_html, check_password_rules, check_phone


class PartnerOut(CamelModel):
    id: uuid.UUID
    user_id: uuid.UUID
    name: str
    phone: str
    email: str
    code: str
    specialty: str
    bio: str
    share_percent: int
    is_active: bool
    created_at: datetime
    courses_count: int
    students_count: int
    clicks: int
    monthly_income: int = 0
    # online — без филиала (управляет SuperAdmin); offline — ведёт занятия в филиале (управляет его директор)
    mode: str = "online"
    branch_id: uuid.UUID | None = None
    branch_name: str | None = None


class PartnerCreateIn(CamelModel):
    name: str = Field(min_length=3, max_length=120)
    phone: str = Field(min_length=9, max_length=20)
    login: str
    password: str
    specialty: str = Field(min_length=2, max_length=120)
    # код больше не вводят — создаётся сам из логина (внутренний, ссылки /p/ нет)
    code: str | None = None
    share_percent: int = Field(ge=5, le=70)
    # онлайн или офлайн; при офлайн обязателен филиал
    mode: str = Field("online", pattern="^(online|offline)$")
    branch_id: uuid.UUID | None = None

    no_html = field_validator("name", "specialty")(check_no_html)
    phone_ok = field_validator("phone")(check_phone)
    login_ok = field_validator("login")(check_login)
    password_ok = field_validator("password")(check_password_rules)

    @field_validator("code")
    @classmethod
    def code_ok(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        value = value.strip().lower()
        if not re.fullmatch(r"[a-z0-9-]{3,30}", value):
            raise ValueError("Код ссылки: латиница, цифры и «-», 3–30 символов")
        return value


class PartnerPatchIn(CamelModel):
    is_active: bool | None = None
    share_percent: int | None = Field(None, ge=5, le=70)
    # смена формата: online (без филиала) / offline (+ branchId)
    mode: str | None = Field(None, pattern="^(online|offline)$")
    branch_id: uuid.UUID | None = None


class CourseIn(CamelModel):
    title: str = Field(min_length=3, max_length=150)
    description: str = Field(min_length=10, max_length=5000)
    level: str = Field(pattern="^(beginner|intermediate|advanced)$")
    format: str = Field(pattern="^(online|offline)$")
    price_monthly: int = Field(ge=50, le=10_000)
    duration_months: int = Field(ge=1, le=12)
    lessons_count: int = Field(ge=1, le=200)

    no_html = field_validator("title", "description")(check_no_html)


class CoursePatchIn(CamelModel):
    title: str | None = Field(None, min_length=3, max_length=150)
    description: str | None = Field(None, min_length=10, max_length=5000)
    level: str | None = Field(None, pattern="^(beginner|intermediate|advanced)$")
    format: str | None = Field(None, pattern="^(online|offline)$")
    price_monthly: int | None = Field(None, ge=50, le=10_000)
    duration_months: int | None = Field(None, ge=1, le=12)
    lessons_count: int | None = Field(None, ge=1, le=200)
    # сам партнёр может только снять курс с публикации; опубликовать — через проверку
    status: str | None = Field(None, pattern="^draft$")

    no_html = field_validator("title", "description")(check_no_html)


class CourseOut(CamelModel):
    id: uuid.UUID
    partner_id: uuid.UUID
    title: str
    description: str
    level: str
    format: str
    price_monthly: int
    duration_months: int
    lessons_count: int
    status: str
    review_comment: str = ""
    students_count: int = 0
    created_at: datetime


class ModuleIn(CamelModel):
    title: str = Field(min_length=2, max_length=150)
    description: str = Field("", max_length=500)

    no_html = field_validator("title", "description")(check_no_html)


class ModulePatchIn(CamelModel):
    title: str | None = Field(None, min_length=2, max_length=150)
    description: str | None = Field(None, max_length=500)

    no_html = field_validator("title", "description")(check_no_html)


class PModuleOut(CamelModel):
    id: uuid.UUID
    course_id: uuid.UUID
    title: str
    description: str
    order: int
    lessons: list[LessonSummary] = []


class Builder(CamelModel):
    course: CourseOut
    modules: list[PModuleOut]


class ReviewCourseOut(CamelModel):
    """Курс партнёра на проверке: у SuperAdmin (онлайн) или директора филиала (офлайн)."""

    course: CourseOut
    partner_name: str
    modules: list[PModuleOut]


class ReturnCourseIn(CamelModel):
    comment: str = Field(min_length=3, max_length=1000)


class LessonCreateIn(CamelModel):
    title: str = Field(min_length=2, max_length=150)
    duration_minutes: int = Field(60, ge=5, le=600)

    no_html = field_validator("title")(check_no_html)


class StudentOut(CamelModel):
    id: uuid.UUID
    partner_id: uuid.UUID
    name: str
    phone: str
    course_id: uuid.UUID
    course_title: str
    status: str
    created_at: datetime


class StudentStatusIn(CamelModel):
    status: str = Field(pattern="^(new|enrolled|rejected)$")


class StudentAddIn(CamelModel):
    """Партнёр сам добавляет своего ученика на свой курс."""

    name: str = Field(min_length=2, max_length=120)
    phone: str = Field(min_length=9, max_length=20)
    course_id: uuid.UUID

    no_html = field_validator("name")(check_no_html)
    phone_ok = field_validator("phone")(check_phone)
