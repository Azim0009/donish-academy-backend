"""Вопросы учеников AI-ментору — ментор группы видит, о чём спрашивают; по ним же дневной лимит."""

import uuid

from sqlalchemy import ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, IdMixin, TimestampMixin


class AiQuestion(IdMixin, TimestampMixin, Base):
    __tablename__ = "ai_questions"

    student_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    group_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("groups.id", ondelete="SET NULL"), index=True)
    lesson_title: Mapped[str | None] = mapped_column(String(200))
    question: Mapped[str] = mapped_column(String(1000))
    answer: Mapped[str] = mapped_column(Text, default="")
