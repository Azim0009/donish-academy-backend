"""Группы: ученики одного курса с одним ментором и расписанием.

Ученик состоит в одной группе (users.group_id). Группа принадлежит филиалу.
"""

import uuid
from datetime import date

from sqlalchemy import Boolean, Date, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, IdMixin, TimestampMixin

GROUP_FORMATS = ("online", "offline")


class Group(IdMixin, TimestampMixin, Base):
    __tablename__ = "groups"

    branch_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("branches.id", ondelete="RESTRICT"), index=True
    )
    track_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tracks.id", ondelete="RESTRICT"), index=True
    )
    # ментора удалили — группа остаётся без ментора, директор назначит нового
    mentor_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    name: Mapped[str] = mapped_column(String(60))
    # «Пн/Ср/Пт · 14:00–16:00»
    schedule: Mapped[str] = mapped_column(String(120), default="")
    format: Mapped[str] = mapped_column(String(10), default="online")
    # кабинет и адрес для офлайн-группы
    room: Mapped[str | None] = mapped_column(String(150))
    capacity: Mapped[int] = mapped_column(Integer, default=16)
    start_date: Mapped[date] = mapped_column(Date)
    # AI-ментор: включает ментор группы; «только подсказки» — без готовых решений
    ai_mentor: Mapped[bool] = mapped_column(Boolean, default=False)
    ai_hints_only: Mapped[bool] = mapped_column(Boolean, default=True)
