"""Обучение: направление (курс) → модули → уроки.

Курс принадлежит филиалу: курсы разных филиалов не связаны.
Директор филиала создаёт и наполняет курс, ментор — уроки курса своей группы,
SuperAdmin включает и выключает курс.
"""

import uuid
from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, IdMixin, TimestampMixin


class Track(IdMixin, TimestampMixin, Base):
    """Направление (курс), например «Fullstack + AI»."""

    __tablename__ = "tracks"

    # филиал курса: другие филиалы его не видят
    branch_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("branches.id", ondelete="RESTRICT"), index=True
    )
    title: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(String(500), default="")
    # иконка на фронтенде: "fullstack", "soon" ...
    icon: Mapped[str] = mapped_column(String(40), default="soon")
    # выключенный курс ученики не видят (курс «в разработке»)
    is_active: Mapped[bool] = mapped_column(Boolean, default=False)
    # технологии курса: ["HTML", "CSS", ...]
    stack: Mapped[list[str]] = mapped_column(JSON, default=list)

    modules: Mapped[list["CourseModule"]] = relationship(
        back_populates="track",
        order_by="CourseModule.position",
        cascade="all, delete-orphan",
    )


class CourseModule(IdMixin, TimestampMixin, Base):
    """Модуль курса, например «Месяц 1 · Frontend». position — порядок (1, 2, 3)."""

    __tablename__ = "course_modules"

    track_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tracks.id", ondelete="CASCADE"), index=True
    )
    title: Mapped[str] = mapped_column(String(150))
    description: Mapped[str] = mapped_column(String(500), default="")
    position: Mapped[int] = mapped_column(Integer)

    track: Mapped[Track] = relationship(back_populates="modules")
    lessons: Mapped[list["Lesson"]] = relationship(
        back_populates="module",
        order_by="Lesson.position",
        cascade="all, delete-orphan",
        lazy="selectin",
    )


class Lesson(IdMixin, TimestampMixin, Base):
    """Урок: теория, видео, пример кода, домашнее задание и тест.

    Пример кода, задание и тест хранятся в JSON-полях: они всегда читаются
    и сохраняются вместе с уроком, отдельные таблицы для них не нужны.
    """

    __tablename__ = "lessons"

    module_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("course_modules.id", ondelete="CASCADE"), index=True
    )
    title: Mapped[str] = mapped_column(String(150))
    position: Mapped[int] = mapped_column(Integer)
    duration_minutes: Mapped[int] = mapped_column(Integer, default=120)
    # сколько Doll ученик получит за урок
    xp_reward: Mapped[int] = mapped_column(Integer, default=50)
    # конспект в markdown
    theory_content: Mapped[str] = mapped_column(Text, default="")
    # видеоурок (YouTube / Google Drive / Vimeo); пусто — видео нет
    video_url: Mapped[str] = mapped_column(String(500), default="")
    # {"html": "...", "css": "...", "js": "..."}
    example_code: Mapped[dict] = mapped_column(JSON, default=dict)
    # домашнее задание; null — задания нет
    exercise: Mapped[dict | None] = mapped_column(JSON)
    # вопросы теста: [{"id", "type", "question", "options", "correctAnswerIndex"}]
    quiz: Mapped[list[dict]] = mapped_column(JSON, default=list)

    module: Mapped[CourseModule] = relationship(back_populates="lessons")


class LessonProgress(IdMixin, TimestampMixin, Base):
    """Прогресс ученика по уроку: тест и «урок пройден». Одна строка на ученика и урок."""

    __tablename__ = "lesson_progress"
    __table_args__ = (UniqueConstraint("user_id", "lesson_id"),)

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    lesson_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("lessons.id", ondelete="CASCADE"), index=True
    )
    # лучший результат теста
    quiz_score: Mapped[int | None] = mapped_column(Integer)
    quiz_total: Mapped[int | None] = mapped_column(Integer)
    quiz_passed: Mapped[bool] = mapped_column(Boolean, default=False)
    # когда урок отмечен пройденным (null — ещё нет)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # сколько Doll получено за урок
    xp_earned: Mapped[int] = mapped_column(Integer, default=0)
