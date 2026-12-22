"""Схемы оплат и панели администратора — как в models.ts и administratorApi.ts фронтенда."""

import re
import uuid
from datetime import datetime

from pydantic import Field, field_validator

from app.core.responses import CamelModel
from app.core.storage import IMAGE_FIELD_MAX
from app.modules.users.schemas import UserListItem, check_no_html, check_password_rules, check_phone

MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


def check_month(value: str) -> str:
    if not MONTH_RE.match(value):
        raise ValueError("Месяц в виде 2026-11")
    return value


class PaymentIn(CamelModel):
    student_id: uuid.UUID
    month: str
    amount: int = Field(gt=0, le=100_000)
    method: str = Field(pattern="^(cash|card|transfer)$")
    note: str = Field("", max_length=300)
    # фото чека перевода / терминала: data URL картинки
    check_photo: str | None = Field(None, max_length=IMAGE_FIELD_MAX)

    month_ok = field_validator("month")(check_month)
    no_html = field_validator("note")(check_no_html)


class PaymentOut(CamelModel):
    id: uuid.UUID
    student_id: uuid.UUID | None
    student_name: str
    month: str
    amount: int
    method: str
    note: str
    received_by_name: str
    created_at: datetime
    receipt_no: str
    branch_name: str
    group_name: str | None
    # временная ссылка на фото чека
    check_photo: str | None


class PaymentRow(CamelModel):
    student_id: uuid.UUID
    name: str
    phone: str
    group_name: str | None
    paid: int
    state: str
    payments: list[PaymentOut]


class PaymentsMonth(CamelModel):
    month: str
    fee: int
    rows: list[PaymentRow]
    collected: int
    expected: int


class TodayGroup(CamelModel):
    id: uuid.UUID
    name: str
    mentor_name: str | None
    time: str
    students_count: int
    capacity: int


class AdministratorDashboard(CamelModel):
    students_count: int
    active_count: int
    groups_count: int
    free_seats: int
    today: list[TodayGroup]
    recent: list[UserListItem]


class StudentCreateIn(CamelModel):
    """Администратор записывает ученика: вход по телефону, пароль задаёт сам."""

    name: str = Field(min_length=2, max_length=120)
    phone: str = Field(min_length=9, max_length=20)
    group_id: str | None = None
    password: str
    # заявка отдела продаж, из которой пришёл ученик (этап 7)
    lead_id: str | None = None

    no_html = field_validator("name")(check_no_html)
    phone_ok = field_validator("phone")(check_phone)
    password_ok = field_validator("password")(check_password_rules)


class PasswordIn(CamelModel):
    password: str

    password_ok = field_validator("password")(check_password_rules)
