"""Схемы этапа 8 (бухгалтер) — как ExpenseEntry, AccountantReport, InventoryItem в models.ts фронтенда."""

import uuid
from datetime import date, datetime

from pydantic import Field, field_validator

from app.core.responses import CamelModel
from app.modules.users.schemas import check_no_html


class ExpenseIn(CamelModel):
    date: date
    category: str = Field(pattern="^(rent|salary|utilities|ads|purchase|equipment|other)$")
    amount: int = Field(gt=0, le=10_000_000)
    description: str = Field("", max_length=300)
    method: str = Field(pattern="^(cash|card|transfer)$")
    employee_id: uuid.UUID | None = None

    no_html = field_validator("description")(check_no_html)


class ExpenseOut(CamelModel):
    id: uuid.UUID
    branch_id: uuid.UUID
    date: date
    category: str
    amount: int
    employee_id: uuid.UUID | None
    employee_name: str | None
    employee_role: str | None
    description: str
    method: str
    created_by: str
    created_at: datetime
    locked: bool


class Employee(CamelModel):
    id: uuid.UUID
    name: str
    role: str


class ReportPeriodIn(CamelModel):
    date_from: date
    date_to: date


class CommentIn(CamelModel):
    comment: str = Field("", max_length=3000)

    no_html = field_validator("comment")(check_no_html)


class ReviewIn(CamelModel):
    accept: bool
    comment: str = Field("", max_length=3000)

    no_html = field_validator("comment")(check_no_html)


class AccountantReportOut(CamelModel):
    id: uuid.UUID
    branch_id: uuid.UUID
    month: str
    status: str
    accountant_name: str
    date_from: date
    date_to: date
    income: int
    payments_count: int
    expenses: list[dict]
    salaries: list[dict]
    comment: str
    director_comment: str | None
    created_at: datetime
    sent_at: datetime | None
    reviewed_at: datetime | None


# ---------- Инвентаризация ----------
class InventoryIn(CamelModel):
    name: str = Field(min_length=2, max_length=150)
    category: str = Field(pattern="^(tech|furniture|education|household|other)$")
    quantity: int = Field(ge=1, le=10_000)
    unit_price: int = Field(ge=0, le=10_000_000)
    location: str = Field(min_length=2, max_length=150)
    responsible: str = Field("", max_length=120)
    status: str = Field(pattern="^(in_use|storage|repair|written_off)$")
    purchased_at: date
    note: str = Field("", max_length=500)

    no_html = field_validator("name", "location", "responsible", "note")(check_no_html)


class InventoryPatchIn(CamelModel):
    name: str | None = Field(None, min_length=2, max_length=150)
    category: str | None = Field(None, pattern="^(tech|furniture|education|household|other)$")
    quantity: int | None = Field(None, ge=1, le=10_000)
    unit_price: int | None = Field(None, ge=0, le=10_000_000)
    location: str | None = Field(None, min_length=2, max_length=150)
    responsible: str | None = Field(None, max_length=120)
    status: str | None = Field(None, pattern="^(in_use|storage|repair|written_off)$")
    purchased_at: date | None = None
    note: str | None = Field(None, max_length=500)

    no_html = field_validator("name", "location", "responsible", "note")(check_no_html)


class LastCheck(CamelModel):
    at: datetime
    found: bool


class InventoryOut(CamelModel):
    id: uuid.UUID
    branch_id: uuid.UUID
    inv_no: str
    name: str
    category: str
    quantity: int
    unit_price: int
    location: str
    responsible: str
    status: str
    purchased_at: date
    note: str
    last_check: LastCheck | None


class InventoryCheckOut(CamelModel):
    id: uuid.UUID
    at: datetime
    by: str
    total: int
    found: int
    missing: list[dict]


class InventoryList(CamelModel):
    items: list[InventoryOut]
    checks: list[InventoryCheckOut]


class CheckIn(CamelModel):
    # id позиции → нашли (true) / нет (false)
    results: dict[str, bool]
