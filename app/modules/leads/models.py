"""Заявки (лиды) отдела продаж.

Воронка: new → contacted → trial (пробный урок) → won (записался) / lost (отказ).
«Записался» — администратор получает уведомление: создать ученику аккаунт и принять оплату.
"""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, IdMixin, TimestampMixin

LEAD_STATUSES = ("new", "contacted", "trial", "won", "lost")
LEAD_SOURCES = ("instagram", "site", "telegram", "call", "walk_in", "referral")
STATUS_RU = {"new": "Новый", "contacted": "Связались", "trial": "Пробный урок", "won": "Записался", "lost": "Отказ"}


class Lead(IdMixin, TimestampMixin, Base):
    __tablename__ = "leads"

    branch_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("branches.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    phone: Mapped[str] = mapped_column(String(20), index=True)
    source: Mapped[str] = mapped_column(String(12))
    course: Mapped[str] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(10), default="new", index=True)
    trial_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lost_reason: Mapped[str | None] = mapped_column(String(300))
    assigned_to_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    # аккаунт ученика, который создал администратор по этой заявке
    student_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))

    notes: Mapped[list["LeadNote"]] = relationship(
        order_by="LeadNote.created_at", cascade="all, delete-orphan", lazy="selectin"
    )


class LeadNote(IdMixin, TimestampMixin, Base):
    __tablename__ = "lead_notes"

    lead_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("leads.id", ondelete="CASCADE"), index=True)
    author_name: Mapped[str] = mapped_column(String(120))
    # call — звонок, note — заметка, status — смена статуса (пишется сама)
    kind: Mapped[str] = mapped_column(String(8))
    text: Mapped[str] = mapped_column(String(2000))
