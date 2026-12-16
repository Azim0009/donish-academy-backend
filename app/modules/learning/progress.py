"""Прогресс ученика: открытые модули, пройденные уроки, тесты, Doll и уровень.

Правила:
- модули открываются по порядку: следующий — когда пройдены ВСЕ уроки предыдущего;
- урок с тестом можно завершить только после сдачи теста;
- Doll за урок начисляются один раз (повторное «Завершить» даёт 0);
- уровень: каждые 300 Doll.
"""

import uuid
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.responses import ApiError
from app.modules.learning.models import CourseModule, Lesson, LessonProgress, Track
from app.modules.learning.schemas import (
    LessonOut,
    ModuleOut,
    ProgressOut,
    QuizResultOut,
    TrackProgress,
)
from app.modules.users.models import User

XP_PER_LEVEL = 300
CALENDAR_DAYS = 112  # 16 недель — как календарь активности во фронтенде


def level_of(xp: int) -> int:
    return xp // XP_PER_LEVEL + 1


async def progress_map(db: AsyncSession, user: User, lesson_ids: list[uuid.UUID]) -> dict:
    """{lesson_id: LessonProgress} ученика для этих уроков."""
    if not lesson_ids:
        return {}
    rows = await db.execute(
        select(LessonProgress).where(
            LessonProgress.user_id == user.id, LessonProgress.lesson_id.in_(lesson_ids)
        )
    )
    return {p.lesson_id: p for p in rows.scalars()}


def _done(progress: dict, lesson: Lesson) -> bool:
    p = progress.get(lesson.id)
    return p is not None and p.completed_at is not None


def apply_progress(modules: list[ModuleOut], db_modules: list[CourseModule], progress: dict) -> None:
    """Заполняет статусы модулей и уроков: completed / in_progress / locked."""
    previous_done = True
    for out, module in zip(modules, db_modules, strict=True):
        done = [_done(progress, lesson) for lesson in module.lessons]
        out.completed_lessons = sum(done)
        out.is_locked = not previous_done
        if out.is_locked:
            out.status = "locked"
        elif module.lessons and all(done):
            out.status = "completed"
        else:
            out.status = "in_progress"
        current_found = False
        for summary, is_done in zip(out.lessons, done, strict=True):
            if is_done:
                summary.status = "completed"
            elif not out.is_locked and not current_found:
                summary.status = "in_progress"  # следующий урок, который надо пройти
                current_found = True
            else:
                summary.status = "not_started"
        previous_done = previous_done and all(done)


async def ensure_unlocked(db: AsyncSession, user: User, lesson: Lesson) -> None:
    """Ученик не открывает уроки закрытого модуля. Сотрудники видят всё."""
    if user.role != "student":
        return
    module = await db.get(CourseModule, lesson.module_id)
    earlier = (
        await db.execute(
            select(CourseModule).where(
                CourseModule.track_id == module.track_id, CourseModule.position < module.position
            )
        )
    ).scalars()
    lessons = [x for m in earlier for x in m.lessons]
    progress = await progress_map(db, user, [x.id for x in lessons])
    if not all(_done(progress, x) for x in lessons):
        raise ApiError(403, "FORBIDDEN", "Этот модуль ещё закрыт: сначала пройдите предыдущий")


async def _row(db: AsyncSession, user: User, lesson: Lesson) -> LessonProgress:
    row = (await progress_map(db, user, [lesson.id])).get(lesson.id)
    if row is None:
        row = LessonProgress(user_id=user.id, lesson_id=lesson.id, quiz_passed=False, xp_earned=0)
        db.add(row)
    return row


async def save_quiz(db: AsyncSession, user: User, lesson: Lesson, result: QuizResultOut) -> None:
    """Запоминаем лучший результат теста ученика."""
    if user.role != "student":
        return
    row = await _row(db, user, lesson)
    if row.quiz_score is None or result.score > row.quiz_score:
        row.quiz_score, row.quiz_total = result.score, result.total
    row.quiz_passed = row.quiz_passed or result.passed
    await db.commit()


async def complete_lesson(db: AsyncSession, user: User, lesson: Lesson) -> int:
    """Отметить урок пройденным. Возвращает, сколько Doll начислено (0 — уже был пройден)."""
    if user.role != "student":
        raise ApiError(403, "FORBIDDEN", "Проходить уроки может только ученик")
    await ensure_unlocked(db, user, lesson)
    # блокируем строку ученика: два одновременных запроса пойдут по очереди,
    # и Doll не начислятся дважды
    me = (
        await db.execute(
            select(User)
            .where(User.id == user.id)
            .with_for_update()
            .execution_options(populate_existing=True)  # свежие Doll из базы
        )
    ).scalar_one()
    row = await _row(db, user, lesson)
    if row.completed_at is not None:
        return 0
    if lesson.quiz and not row.quiz_passed:
        raise ApiError(422, "VALIDATION_ERROR", "Сначала сдайте тест урока")
    row.completed_at = datetime.now(UTC)
    row.xp_earned = lesson.xp_reward
    me.xp += lesson.xp_reward
    await db.commit()
    return lesson.xp_reward


def track_progress(modules: list[ModuleOut]) -> TrackProgress:
    total = sum(m.lessons_count for m in modules)
    done = sum(m.completed_lessons for m in modules)
    return TrackProgress(
        completed_modules=sum(1 for m in modules if m.status == "completed"),
        total_modules=len(modules),
        percent=round(done / total * 100) if total else 0,
    )


async def my_track(db: AsyncSession, user: User) -> Track | None:
    """Курс ученика: курс его группы. Нет группы — первый включённый курс его филиала с модулями."""
    if user.group is not None:
        return await db.get(Track, user.group.track_id)
    if user.branch_id is None:
        return None  # без филиала курса нет (партнёр, SuperAdmin)
    query = (
        select(Track)
        .where(Track.is_active.is_(True), Track.branch_id == user.branch_id)
        .order_by(Track.created_at)
    )
    tracks = (await db.execute(query)).scalars()
    for track in tracks:
        if await db.scalar(select(CourseModule.id).where(CourseModule.track_id == track.id).limit(1)):
            return track
    return None


def _streak(days: set[date], today: date) -> int:
    """Сколько дней подряд ученик что-то проходил (сегодня или вчера — серия ещё жива)."""
    day = today if today in days else today - timedelta(days=1)
    streak = 0
    while day in days:
        streak += 1
        day -= timedelta(days=1)
    return streak


async def my_progress(
    db: AsyncSession, user: User, track: Track | None, modules: list[ModuleOut], db_modules: list[CourseModule]
) -> ProgressOut:
    rows = list(
        (await db.execute(select(LessonProgress).where(LessonProgress.user_id == user.id))).scalars()
    )
    today = datetime.now(UTC).date()
    per_day: dict[date, int] = {}
    for r in rows:
        if r.completed_at:
            d = r.completed_at.date()
            per_day[d] = per_day.get(d, 0) + 1
    quizzes = [r.quiz_score / r.quiz_total for r in rows if r.quiz_total]

    current = None
    for out, module in zip(modules, db_modules, strict=True):
        for summary, lesson in zip(out.lessons, module.lessons, strict=True):
            if summary.status == "in_progress":
                current = {"id": lesson.id, "title": lesson.title, "module_title": module.title}
                break
        if current:
            break

    level = level_of(user.xp)
    return ProgressOut(
        user_id=user.id,
        track_id=track.id if track else None,
        xp_earned=user.xp,
        level=level,
        xp_for_next_level=level * XP_PER_LEVEL,
        xp_in_level=user.xp - (level - 1) * XP_PER_LEVEL,
        completed_lessons=sum(m.completed_lessons for m in modules),
        total_lessons=sum(m.lessons_count for m in modules),
        streak_days=_streak(set(per_day), today),
        quiz_average=round(sum(quizzes) / len(quizzes) * 100) if quizzes else 0,
        activity_calendar=[
            {"date": (today - timedelta(days=i)).isoformat(), "count": per_day.get(today - timedelta(days=i), 0)}
            for i in range(CALENDAR_DAYS - 1, -1, -1)
        ],
        current_lesson=current,
    )


def lesson_status(out: LessonOut, row: LessonProgress | None) -> None:
    if row and row.completed_at:
        out.status = "completed"
    elif row:
        out.status = "in_progress"
