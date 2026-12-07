"""Схемы онлайн-уроков — как LiveSession и LiveSessionInput в models.ts."""

import uuid
from datetime import datetime
from urllib.parse import urlparse

from pydantic import Field, field_validator

from app.core.responses import CamelModel


def check_https(value: str | None) -> str | None:
    """Ссылка только https:// с нормальным адресом (как isValidHttpsUrl во фронтенде)."""
    if value is None or not value.strip():
        return None
    value = value.strip()
    parsed = urlparse(value)
    if parsed.scheme != "https" or "." not in (parsed.hostname or ""):
        raise ValueError("Ссылка должна начинаться с https://")
    return value


def detect_provider(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    if host == "meet.google.com":
        return "google_meet"
    if host == "zoom.us" or host.endswith(".zoom.us"):
        return "zoom"
    if host in ("t.me", "telegram.me"):
        return "telegram"
    if host == "meet.jit.si" or host.endswith(".jitsi.net") or host == "8x8.vc":
        return "jitsi"
    return "other"


class LiveSessionOut(CamelModel):
    id: uuid.UUID
    group_id: uuid.UUID
    group_name: str
    lesson_id: uuid.UUID
    lesson_title: str
    # номер урока в курсе (1–36)
    lesson_order: int
    module_title: str
    mentor_name: str
    starts_at: datetime
    duration_minutes: int
    join_url: str
    provider: str
    recording_url: str | None
    is_cancelled: bool


class LiveSessionIn(CamelModel):
    group_id: uuid.UUID
    lesson_id: uuid.UUID
    starts_at: datetime
    duration_minutes: int = Field(120, ge=15, le=480)
    join_url: str
    recording_url: str | None = None

    https = field_validator("join_url", "recording_url")(check_https)

    @field_validator("join_url")
    @classmethod
    def required(cls, value: str | None) -> str:
        if not value:
            raise ValueError("Вставьте ссылку на звонок")
        return value


class LiveSessionPatch(CamelModel):
    group_id: uuid.UUID | None = None
    lesson_id: uuid.UUID | None = None
    starts_at: datetime | None = None
    duration_minutes: int | None = Field(None, ge=15, le=480)
    join_url: str | None = None
    recording_url: str | None = None
    is_cancelled: bool | None = None

    https = field_validator("join_url", "recording_url")(check_https)


class CourseLessonOut(CamelModel):
    id: uuid.UUID
    title: str
    number: int
    module_title: str
    track_title: str = ""
