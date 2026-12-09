"""Схемы отчёта директора — как BranchReport в models.ts фронтенда."""

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.core.responses import CamelModel
from app.modules.users.schemas import check_no_html


class ReportOut(CamelModel):
    id: uuid.UUID
    branch_id: uuid.UUID
    branch_name: str
    director_name: str
    month: str
    date_from: date
    date_to: date
    status: str
    metrics: dict
    income: int
    expenses: list[dict]
    achievements: str
    problems: str
    plans: str
    review_comment: str | None
    created_at: datetime
    updated_at: datetime
    sent_at: datetime | None
    reviewed_at: datetime | None


class PeriodIn(CamelModel):
    date_from: date
    date_to: date


class ExpenseLine(BaseModel):
    id: str = Field(max_length=60)
    category: str = Field(pattern="^(rent|salary|utilities|ads|purchase|equipment|other)$")
    amount: int = Field(ge=0, le=100_000_000)
    note: str = Field("", max_length=300)

    no_html = field_validator("note")(check_no_html)


class ReportUpdateIn(CamelModel):
    expenses: list[ExpenseLine] | None = Field(None, max_length=50)
    achievements: str | None = Field(None, max_length=5000)
    problems: str | None = Field(None, max_length=5000)
    plans: str | None = Field(None, max_length=5000)

    no_html = field_validator("achievements", "problems", "plans")(check_no_html)


class MissingBranch(CamelModel):
    branch_id: uuid.UUID
    branch_name: str
    director_name: str | None


class SuperReports(CamelModel):
    reports: list[ReportOut]
    missing: list[MissingBranch]
    months: list[str]


class ReportWithPrevious(CamelModel):
    report: ReportOut
    previous: ReportOut | None


class DecisionIn(CamelModel):
    decision: Literal["accepted", "returned"]
    comment: str = Field("", max_length=3000)

    no_html = field_validator("comment")(check_no_html)
