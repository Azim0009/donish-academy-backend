"""Задачи сотрудникам: директор → сотрудники филиала, SuperAdmin → директора,
администратор → уборщик и продажи. Исполнитель двигает задачу до «На проверке»,
закрывает тот, кто поставил."""

import uuid
from datetime import date

from sqlalchemy import Date, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, IdMixin, TimestampMixin

# кто кому может ставить задачи — как TASK_ASSIGN во фронтенде
TASK_ASSIGN = {
    "super_admin": ("director",),
    "director": ("administrator", "mentor", "accountant", "cleaner", "sales"),
    "administrator": ("cleaner", "sales"),
}
ASSIGNEE_STATUSES = ("todo", "in_progress", "review")


class Task(IdMixin, TimestampMixin, Base):
    __tablename__ = "tasks"

    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    # todo / in_progress / review / done
    status: Mapped[str] = mapped_column(String(12), default="todo", index=True)
    # low / medium / high
    priority: Mapped[str] = mapped_column(String(8), default="medium")
    due_date: Mapped[date | None] = mapped_column(Date)
    assignee_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_by_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    branch_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("branches.id", ondelete="CASCADE"), index=True)

    comments: Mapped[list["TaskComment"]] = relationship(
        order_by="TaskComment.created_at", cascade="all, delete-orphan", lazy="selectin"
    )


class TaskComment(IdMixin, TimestampMixin, Base):
    __tablename__ = "task_comments"

    task_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"), index=True)
    author_name: Mapped[str] = mapped_column(String(120))
    text: Mapped[str] = mapped_column(String(2000))
