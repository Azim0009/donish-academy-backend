"""Этап 5: работы учеников и журнал баллов.

Submission — решение домашнего задания урока (код ученика). Ментор группы
принимает его или возвращает с комментарием.

WeekScore — баллы ученика за неделю (3 урока), как в CRM Donish:
посещение a1–a3 (0/1/2), ДЗ h1–h3 (0–10), бонус (0–14), экзамен недели (0–50).
ExtraExam — решение по доп. экзамену, когда итог месяца 75–79.
"""

import uuid
from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, SmallInteger, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, IdMixin, TimestampMixin

SCORE_FIELDS = ("a1", "a2", "a3", "h1", "h2", "h3", "bonus", "exam")


class Submission(IdMixin, TimestampMixin, Base):
    __tablename__ = "submissions"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    lesson_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("lessons.id", ondelete="CASCADE"), index=True)
    # группа на момент отправки: по ней работа попадает к ментору
    group_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("groups.id", ondelete="SET NULL"), index=True)
    code: Mapped[dict] = mapped_column(JSON)
    # pending — на проверке, passed — принято, failed — не принято
    status: Mapped[str] = mapped_column(String(10), default="pending", index=True)
    feedback: Mapped[str | None] = mapped_column(Text)
    attempt: Mapped[int] = mapped_column(SmallInteger, default=1)
    reviewed_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class WeekScore(IdMixin, TimestampMixin, Base):
    __tablename__ = "week_scores"
    __table_args__ = (UniqueConstraint("student_id", "month", "week"),)

    student_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    month: Mapped[int] = mapped_column(SmallInteger)
    week: Mapped[int] = mapped_column(SmallInteger)
    a1: Mapped[int | None] = mapped_column(SmallInteger)
    a2: Mapped[int | None] = mapped_column(SmallInteger)
    a3: Mapped[int | None] = mapped_column(SmallInteger)
    h1: Mapped[int | None] = mapped_column(SmallInteger)
    h2: Mapped[int | None] = mapped_column(SmallInteger)
    h3: Mapped[int | None] = mapped_column(SmallInteger)
    bonus: Mapped[int | None] = mapped_column(SmallInteger)
    exam: Mapped[int | None] = mapped_column(SmallInteger)


class ExtraExam(IdMixin, TimestampMixin, Base):
    __tablename__ = "extra_exams"
    __table_args__ = (UniqueConstraint("student_id", "month"),)

    student_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    month: Mapped[int] = mapped_column(SmallInteger)
    passed: Mapped[bool] = mapped_column(Boolean)
