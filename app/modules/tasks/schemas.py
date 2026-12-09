"""Схемы задач — как Task, TaskAssignee в models.ts фронтенда."""

import uuid
from datetime import date, datetime

from pydantic import Field, field_validator

from app.core.responses import CamelModel
from app.modules.users.schemas import check_no_html


class TaskCommentOut(CamelModel):
    id: uuid.UUID
    author_name: str
    text: str
    created_at: datetime


class TaskOut(CamelModel):
    id: uuid.UUID
    title: str
    description: str
    status: str
    priority: str
    due_date: date | None
    assignee_id: uuid.UUID
    assignee_name: str
    assignee_role: str
    branch_id: uuid.UUID | None
    branch_name: str | None
    created_by_id: uuid.UUID
    created_by_name: str
    created_by_role: str
    created_at: datetime
    updated_at: datetime
    comments: list[TaskCommentOut]


class TaskAssignee(CamelModel):
    id: uuid.UUID
    name: str
    role: str
    branch_name: str | None


class TaskList(CamelModel):
    tasks: list[TaskOut]
    me: TaskAssignee


class TaskCreateIn(CamelModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = Field("", max_length=5000)
    priority: str = Field("medium", pattern="^(low|medium|high)$")
    due_date: date | None = None
    assignee_id: uuid.UUID

    no_html = field_validator("title", "description")(check_no_html)


class TaskUpdateIn(CamelModel):
    title: str | None = Field(None, min_length=1, max_length=200)
    description: str | None = Field(None, max_length=5000)
    status: str | None = Field(None, pattern="^(todo|in_progress|review|done)$")
    priority: str | None = Field(None, pattern="^(low|medium|high)$")
    due_date: date | None = None

    no_html = field_validator("title", "description")(check_no_html)


class CommentIn(CamelModel):
    text: str = Field(min_length=1, max_length=2000)

    no_html = field_validator("text")(check_no_html)
