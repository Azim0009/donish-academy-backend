"""Схемы этапа 5 — как Submission, WeekScore, GroupScores, MyScores в models.ts фронтенда."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import Field, field_validator

from app.core.responses import CamelModel
from app.modules.learning.schemas import CodeFiles
from app.modules.users.schemas import check_no_html


# ---------- Работы ----------
class SubmitIn(CamelModel):
    code: CodeFiles

    @field_validator("code")
    @classmethod
    def not_too_big(cls, v: CodeFiles) -> CodeFiles:
        if len(v.html) + len(v.css) + len(v.js) > 100_000:
            raise ValueError("Код слишком большой (больше 100 000 символов)")
        return v


class SubmitOut(CamelModel):
    id: uuid.UUID
    status: str
    submitted_at: datetime


class SubmissionOut(CamelModel):
    id: uuid.UUID
    user_id: uuid.UUID
    student_name: str
    group_name: str
    exercise_id: str
    exercise_title: str
    lesson_title: str
    module_title: str
    code: CodeFiles
    status: str
    submitted_at: datetime
    feedback: str | None = None
    attempt: int


class ReviewIn(CamelModel):
    status: Literal["passed", "failed"]
    feedback: str = Field("", max_length=2000)

    no_html = field_validator("feedback")(check_no_html)


# ---------- Баллы ----------
class WeekScoreIn(CamelModel):
    student_id: uuid.UUID
    month: int = Field(ge=1, le=3)
    week: int = Field(ge=1, le=4)
    a1: int | None = None
    a2: int | None = None
    a3: int | None = None
    h1: int | None = None
    h2: int | None = None
    h3: int | None = None
    bonus: int | None = None
    exam: int | None = None


class WeekScoreOut(CamelModel):
    student_id: uuid.UUID
    month: int
    week: int
    a1: int | None
    a2: int | None
    a3: int | None
    h1: int | None
    h2: int | None
    h3: int | None
    bonus: int | None
    exam: int | None
    updated_at: datetime | None = None


class ExtraExamIn(CamelModel):
    student_id: uuid.UUID
    month: int = Field(ge=1, le=3)
    # None — отменить решение
    passed: bool | None


class ExtraExamOut(CamelModel):
    student_id: uuid.UUID
    month: int
    passed: bool


class ScoreStudent(CamelModel):
    id: uuid.UUID
    name: str
    phone: str
    is_blocked: bool


class ScoreGroup(CamelModel):
    id: uuid.UUID
    name: str
    track_title: str
    schedule: str


class GroupScoresOut(CamelModel):
    group: ScoreGroup
    month: int
    current_month: int
    current_week: int
    students: list[ScoreStudent]
    weeks: list[WeekScoreOut]
    extra: list[ExtraExamOut]


class MonthScores(CamelModel):
    month: int
    weeks: list[WeekScoreOut | None]
    extra: ExtraExamOut | None


class MyScoresOut(CamelModel):
    group_name: str
    mentor_name: str | None
    current_month: int
    current_week: int
    months: list[MonthScores]
