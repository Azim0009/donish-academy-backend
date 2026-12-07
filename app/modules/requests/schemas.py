"""Схемы запросов — как CrossRequest в models.ts фронтенда."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import Field, field_validator

from app.core.responses import CamelModel
from app.modules.users.schemas import check_no_html


class CrossRequestOut(CamelModel):
    id: uuid.UUID
    type: str
    from_branch: str
    to_branch: str | None
    subject: str
    comment: str
    created_by: str
    created_at: datetime
    status: str


class RequestStatusIn(CamelModel):
    status: Literal["approved", "rejected"]


class GroupDeleteRequestIn(CamelModel):
    # почему удалить — увидит SuperAdmin
    comment: str = Field("", max_length=500)

    no_html = field_validator("comment")(check_no_html)
