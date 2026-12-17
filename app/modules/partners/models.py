"""Партнёры-преподаватели (этап 9).

Партнёр — человек со своими курсами (не филиал). У него публичная страница /p/<code>,
где ученики оставляют заявки. Доход партнёра — доля (%) от оплат его учеников.
Курс партнёра наполняется так же, как курс академии: модули → уроки.
"""

import uuid

from sqlalchemy import JSON, Boolean, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, IdMixin, TimestampMixin


class Partner(IdMixin, TimestampMixin, Base):
    __tablename__ = "partners"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    # код ссылки: /p/<code>
    code: Mapped[str] = mapped_column(String(30), unique=True)
    specialty: Mapped[str] = mapped_column(String(120))
    bio: Mapped[str] = mapped_column(Text, default="")
    share_percent: Mapped[int] = mapped_column(Integer)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    clicks: Mapped[int] = mapped_column(Integer, default=0)


class PartnerCourse(IdMixin, TimestampMixin, Base):
    __tablename__ = "partner_courses"

    partner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("partners.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(150))
    description: Mapped[str] = mapped_column(Text)
    level: Mapped[str] = mapped_column(String(14))
    format: Mapped[str] = mapped_column(String(8))
    price_monthly: Mapped[int] = mapped_column(Integer)
    duration_months: Mapped[int] = mapped_column(Integer)
    lessons_count: Mapped[int] = mapped_column(Integer)
    # draft (черновик) / pending (на проверке) / returned (вернули) / published (принят и опубликован)
    status: Mapped[str] = mapped_column(String(10), default="draft")
    # почему вернули — пишет проверяющий
    review_comment: Mapped[str] = mapped_column(Text, default="", server_default="")


class PartnerModule(IdMixin, TimestampMixin, Base):
    __tablename__ = "partner_modules"

    course_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("partner_courses.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(150))
    description: Mapped[str] = mapped_column(String(500), default="")
    position: Mapped[int] = mapped_column(Integer)


class PartnerLesson(IdMixin, TimestampMixin, Base):
    __tablename__ = "partner_lessons"

    module_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("partner_modules.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(150))
    position: Mapped[int] = mapped_column(Integer)
    duration_minutes: Mapped[int] = mapped_column(Integer, default=60)
    theory_content: Mapped[str] = mapped_column(Text, default="")
    video_url: Mapped[str] = mapped_column(String(500), default="")
    example_code: Mapped[dict] = mapped_column(JSON, default=dict)
    exercise: Mapped[dict | None] = mapped_column(JSON)
    quiz: Mapped[list] = mapped_column(JSON, default=list)


class PartnerStudent(IdMixin, TimestampMixin, Base):
    """Заявка с публичной страницы партнёра."""

    __tablename__ = "partner_students"

    partner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("partners.id", ondelete="CASCADE"), index=True)
    course_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("partner_courses.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    phone: Mapped[str] = mapped_column(String(20))
    # new / enrolled / rejected
    status: Mapped[str] = mapped_column(String(10), default="new")
