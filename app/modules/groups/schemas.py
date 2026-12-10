"""Схемы групп — как Group, GroupMember, MyGroup в models.ts фронтенда."""

import uuid
from datetime import date, datetime

from pydantic import Field, field_validator

from app.core.responses import CamelModel
from app.modules.assessment.schemas import SubmissionOut
from app.modules.users.schemas import UserListItem, check_no_html


class GroupOut(CamelModel):
    id: uuid.UUID
    branch_id: uuid.UUID
    track_id: uuid.UUID
    track_title: str
    name: str
    schedule: str
    format: str
    room: str | None
    ai_mentor: bool
    ai_hints_only: bool
    mentor_id: uuid.UUID | None
    mentor_name: str | None
    students_count: int
    capacity: int
    avg_progress: int
    # работы на проверке — этап 5
    pending_reviews: int = 0
    start_date: date
    # директор отправил запрос на удаление — ждёт решения SuperAdmin
    delete_requested: bool = False


class GroupMember(CamelModel):
    id: uuid.UUID
    name: str
    email: str | None
    progress: int
    xp: int
    current_module: str
    quiz_average: int
    last_active_at: datetime
    is_blocked: bool


class GroupDetail(CamelModel):
    group: GroupOut
    members: list[GroupMember]


class DirectorGroupDetail(CamelModel):
    group: GroupOut
    members: list[UserListItem]


class MyGroupOut(CamelModel):
    id: uuid.UUID
    name: str
    format: str
    room: str | None
    schedule: str
    mentor_name: str | None
    ai_mentor: bool
    ai_hints_only: bool


class MentorDashboard(CamelModel):
    groups_count: int
    students_count: int
    # работы на проверке
    pending_count: int = 0
    avg_progress: int
    groups: list[GroupOut]
    pending: list[SubmissionOut] = []
    lagging: list[GroupMember]


class ModuleProgress(CamelModel):
    id: uuid.UUID
    title: str
    lessons_count: int
    completed_lessons: int
    quiz_score: int | None


class StudentDetail(CamelModel):
    student: UserListItem
    modules: list[ModuleProgress]
    # работы ученика
    submissions: list[SubmissionOut] = []


class GroupAiInfo(CamelModel):
    ai_mentor: bool
    ai_hints_only: bool
    # вопросы учеников AI за неделю
    week_count: int = 0
    asked_students: int = 0
    recent: list[dict] = []


def _check_format(value: str) -> str:
    if value not in ("online", "offline"):
        raise ValueError("Формат: online или offline")
    return value


class GroupCreateIn(CamelModel):
    name: str = Field(min_length=2, max_length=60)
    mentor_id: uuid.UUID | None = None
    schedule: str = Field("", max_length=120)
    capacity: int = Field(16, ge=1, le=100)
    format: str = "online"
    room: str | None = Field(None, max_length=150)
    # курс группы; не указан — основной включённый курс
    track_id: uuid.UUID | None = None
    start_date: date | None = None

    no_html = field_validator("name", "schedule", "room")(check_no_html)
    format_ok = field_validator("format")(_check_format)


class GroupUpdateIn(CamelModel):
    """Что директор может поменять у группы: название, ментора, формат.

    Курс не меняется: прогресс учеников привязан к урокам курса.
    Поле не прислали — оно не меняется.
    """

    name: str | None = Field(None, min_length=2, max_length=60)
    mentor_id: uuid.UUID | None = None
    format: str | None = None
    room: str | None = Field(None, max_length=150)

    no_html = field_validator("name", "room")(check_no_html)

    @field_validator("format")
    @classmethod
    def format_ok(cls, value: str | None) -> str | None:
        return None if value is None else _check_format(value)


class GroupAiIn(CamelModel):
    ai_mentor: bool | None = None
    ai_hints_only: bool | None = None
