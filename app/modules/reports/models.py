"""Отчёт директора филиала SuperAdmin (этап 8).

Показатели и доход подтягиваются сами. Если бухгалтер за тот же период прислал
отчёт и директор его принял — деньги берутся из него, иначе из оплат и журнала расходов.
"""

import uuid
from datetime import date, datetime

from sqlalchemy import JSON, Date, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, IdMixin, TimestampMixin


class BranchReport(IdMixin, TimestampMixin, Base):
    __tablename__ = "branch_reports"

    branch_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("branches.id", ondelete="CASCADE"), index=True)
    branch_name: Mapped[str] = mapped_column(String(150))
    director_name: Mapped[str] = mapped_column(String(120))
    # месяц даты «по» — для группировки у SuperAdmin
    month: Mapped[str] = mapped_column(String(7), index=True)
    date_from: Mapped[date] = mapped_column(Date)
    date_to: Mapped[date] = mapped_column(Date)
    # draft / sent / accepted / returned
    status: Mapped[str] = mapped_column(String(10), default="draft", index=True)
    metrics: Mapped[dict] = mapped_column(JSON, default=dict)
    income: Mapped[int] = mapped_column(Integer, default=0)
    expenses: Mapped[list] = mapped_column(JSON, default=list)
    achievements: Mapped[str] = mapped_column(Text, default="")
    problems: Mapped[str] = mapped_column(Text, default="")
    plans: Mapped[str] = mapped_column(Text, default="")
    review_comment: Mapped[str | None] = mapped_column(Text)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
