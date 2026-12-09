"""Оплаты учеников (этап 6).

Деньги — важные записи, поэтому имя ученика, группу и кто принял сохраняем текстом:
квитанция остаётся правильной, даже если ученика удалят или переведут.
Номер квитанции DA-2026-00001: свой счётчик на каждый год, общий для сети.
"""

import uuid

from sqlalchemy import ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, IdMixin, TimestampMixin

PAYMENT_METHODS = ("cash", "card", "transfer")


class Payment(IdMixin, TimestampMixin, Base):
    __tablename__ = "payments"
    __table_args__ = (UniqueConstraint("receipt_year", "receipt_seq"),)

    branch_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("branches.id", ondelete="RESTRICT"), index=True)
    student_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    student_name: Mapped[str] = mapped_column(String(120))
    group_name: Mapped[str | None] = mapped_column(String(60))
    # за какой месяц: «2026-11»
    month: Mapped[str] = mapped_column(String(7), index=True)
    amount: Mapped[int] = mapped_column(Integer)
    method: Mapped[str] = mapped_column(String(10))
    note: Mapped[str] = mapped_column(String(300), default="")
    # путь к фото чека в закрытом хранилище (наличные — без фото)
    check_photo: Mapped[str | None] = mapped_column(String(300))
    received_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    received_by_name: Mapped[str] = mapped_column(String(120))
    receipt_year: Mapped[int] = mapped_column(Integer)
    receipt_seq: Mapped[int] = mapped_column(Integer)
    receipt_no: Mapped[str] = mapped_column(String(20), unique=True)
