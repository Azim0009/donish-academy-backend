"""Отметки «напоминание уже отправлено» — чтобы одно напоминание не пришло дважды."""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class ReminderSent(Base):
    """Одна строка = одному человеку уже отправили напоминание с этим ключом.

    Ключ: "live:<id урока>" (урок через 30 минут) или "pay:2027-01" (оплата за месяц).
    Пара (user_id, key) уникальна: даже если два процесса сработают одновременно,
    напоминание запишется один раз.
    """

    __tablename__ = "reminders_sent"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
