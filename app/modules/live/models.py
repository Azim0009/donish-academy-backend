"""Онлайн-урок: ментор назначает группе урок курса со ссылкой на звонок.

Сам звонок идёт во внешнем сервисе (Google Meet, Zoom, Telegram, Jitsi) —
платформа хранит ссылку, время и запись после урока.
"""

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, IdMixin, TimestampMixin


class LiveSession(IdMixin, TimestampMixin, Base):
    __tablename__ = "live_sessions"

    group_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("groups.id", ondelete="CASCADE"), index=True
    )
    lesson_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("lessons.id", ondelete="CASCADE"), index=True
    )
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    duration_minutes: Mapped[int] = mapped_column(Integer, default=120)
    join_url: Mapped[str] = mapped_column(String(500))
    # google_meet | zoom | telegram | jitsi | other — определяем по ссылке
    provider: Mapped[str] = mapped_column(String(20), default="other")
    # запись после урока (YouTube / Google Drive / Vimeo)
    recording_url: Mapped[str | None] = mapped_column(String(500))
    is_cancelled: Mapped[bool] = mapped_column(Boolean, default=False)
