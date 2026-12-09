"""Деньги филиала (этап 8): журнал расходов, отчёт бухгалтера, инвентаризация.

Журнал расходов — каждая выплата и покупка отдельной строкой.
Отчёт бухгалтера директору собирается сам: приход из оплат, расходы из журнала.
Когда отчёт отправлен, записи журнала за его период менять нельзя (они «заперты»).
"""

import uuid
from datetime import date, datetime

from sqlalchemy import JSON, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, IdMixin, TimestampMixin

EXPENSE_CATEGORIES = ("rent", "salary", "utilities", "ads", "purchase", "equipment", "other")
STAFF_ROLES = ("director", "administrator", "accountant", "mentor", "sales", "cleaner")


class ExpenseEntry(IdMixin, TimestampMixin, Base):
    __tablename__ = "expense_entries"

    branch_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("branches.id", ondelete="CASCADE"), index=True)
    # когда заплатили
    date: Mapped[date] = mapped_column(Date, index=True)
    category: Mapped[str] = mapped_column(String(12))
    amount: Mapped[int] = mapped_column(Integer)
    # зарплата — кому (имя и роль сохраняем текстом)
    employee_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    employee_name: Mapped[str | None] = mapped_column(String(120))
    employee_role: Mapped[str | None] = mapped_column(String(20))
    description: Mapped[str] = mapped_column(String(300), default="")
    method: Mapped[str] = mapped_column(String(10))
    created_by: Mapped[str] = mapped_column(String(120))


class AccountantReport(IdMixin, TimestampMixin, Base):
    __tablename__ = "accountant_reports"

    branch_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("branches.id", ondelete="CASCADE"), index=True)
    # месяц даты «по»: «2026-11»
    month: Mapped[str] = mapped_column(String(7), index=True)
    # draft / sent / accepted / returned
    status: Mapped[str] = mapped_column(String(10), default="draft", index=True)
    accountant_name: Mapped[str] = mapped_column(String(120))
    date_from: Mapped[date] = mapped_column(Date)
    date_to: Mapped[date] = mapped_column(Date)
    # цифры — снимок на момент отправки (черновик пересобирается при каждом открытии)
    income: Mapped[int] = mapped_column(Integer, default=0)
    payments_count: Mapped[int] = mapped_column(Integer, default=0)
    expenses: Mapped[list] = mapped_column(JSON, default=list)
    salaries: Mapped[list] = mapped_column(JSON, default=list)
    comment: Mapped[str] = mapped_column(Text, default="")
    director_comment: Mapped[str | None] = mapped_column(Text)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class InventoryItem(IdMixin, TimestampMixin, Base):
    __tablename__ = "inventory_items"
    __table_args__ = (UniqueConstraint("branch_id", "inv_seq"),)

    branch_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("branches.id", ondelete="CASCADE"), index=True)
    inv_seq: Mapped[int] = mapped_column(Integer)
    # INV-0001 — свой счётчик в каждом филиале
    inv_no: Mapped[str] = mapped_column(String(12))
    name: Mapped[str] = mapped_column(String(150))
    category: Mapped[str] = mapped_column(String(12))
    quantity: Mapped[int] = mapped_column(Integer)
    unit_price: Mapped[int] = mapped_column(Integer)
    location: Mapped[str] = mapped_column(String(150))
    responsible: Mapped[str] = mapped_column(String(120), default="")
    status: Mapped[str] = mapped_column(String(12))
    purchased_at: Mapped[date] = mapped_column(Date)
    note: Mapped[str] = mapped_column(String(500), default="")
    last_check_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_check_found: Mapped[bool | None] = mapped_column()


class InventoryCheck(IdMixin, TimestampMixin, Base):
    __tablename__ = "inventory_checks"

    branch_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("branches.id", ondelete="CASCADE"), index=True)
    by: Mapped[str] = mapped_column(String(120))
    total: Mapped[int] = mapped_column(Integer)
    found: Mapped[int] = mapped_column(Integer)
    # [{id, invNo, name}] — снимок, чего не нашли
    missing: Mapped[list] = mapped_column(JSON, default=list)
