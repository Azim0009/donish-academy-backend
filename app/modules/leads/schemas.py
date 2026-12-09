"""Схемы лидов — как Lead, LeadStats в models.ts фронтенда."""

import uuid
from datetime import datetime

from pydantic import Field, field_validator

from app.core.responses import CamelModel
from app.modules.users.schemas import check_no_html, check_phone


class LeadNoteOut(CamelModel):
    id: uuid.UUID
    author_name: str
    kind: str
    text: str
    created_at: datetime


class LeadOut(CamelModel):
    id: uuid.UUID
    name: str
    phone: str
    source: str
    course: str
    status: str
    trial_at: datetime | None
    lost_reason: str | None
    assigned_to_id: uuid.UUID | None
    assigned_to_name: str | None
    branch_id: uuid.UUID
    branch_name: str
    student_id: uuid.UUID | None
    notes: list[LeadNoteOut]
    created_at: datetime
    updated_at: datetime


class LeadStats(CamelModel):
    by_status: dict[str, int]
    by_source: dict[str, int]
    conversion: int
    new_today: int
    trials_today: int


class LeadCreateIn(CamelModel):
    name: str = Field(min_length=2, max_length=120)
    phone: str = Field(min_length=9, max_length=20)
    source: str = Field(pattern="^(instagram|site|telegram|call|walk_in|referral)$")
    course: str = Field("", max_length=120)
    comment: str = Field("", max_length=2000)

    no_html = field_validator("name", "course", "comment")(check_no_html)
    phone_ok = field_validator("phone")(check_phone)


class LeadUpdateIn(CamelModel):
    status: str | None = Field(None, pattern="^(new|contacted|trial|won|lost)$")
    trial_at: datetime | None = None
    lost_reason: str | None = Field(None, max_length=300)
    name: str | None = Field(None, min_length=2, max_length=120)
    phone: str | None = Field(None, min_length=9, max_length=20)
    course: str | None = Field(None, max_length=120)
    source: str | None = Field(None, pattern="^(instagram|site|telegram|call|walk_in|referral)$")
    # «взять себе» — продажник становится ответственным
    take_me: bool = False

    no_html = field_validator("lost_reason", "name", "course")(check_no_html)
    phone_ok = field_validator("phone")(check_phone)


class LeadNoteIn(CamelModel):
    text: str = Field(min_length=1, max_length=2000)
    kind: str = Field("note", pattern="^(call|note)$")

    no_html = field_validator("text")(check_no_html)
