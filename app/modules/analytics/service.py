"""Статистика (этап 8): считаем из настоящих данных — оплат, учеников, прогресса.

Все функции берут список филиалов (None — вся сеть) и отдают готовые цифры
для «Обзора» директора, SuperAdmin и страницы «Финансы».
"""

import uuid
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import func, select, true
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.groups.models import Group
from app.modules.learning.models import CourseModule, Lesson, LessonProgress
from app.modules.payments.models import Payment
from app.modules.users.models import User

TZ = "Asia/Dushanbe"
MONTHS_RU = ["янв", "фев", "мар", "апр", "мая", "июн", "июл", "авг", "сен", "окт", "ноя", "дек"]


def pct(cur: float, prev: float) -> float:
    """% изменения к прошлому периоду: 100 → 120 = 20.0"""
    return round((cur - prev) / prev * 100, 1) if prev else 0.0


def now() -> datetime:
    return datetime.now(UTC)


def _branch_filter(column, branch_ids: list[uuid.UUID] | None):
    return true() if branch_ids is None else column.in_(branch_ids)


async def revenue_by_branch(
    db: AsyncSession, branch_ids: list[uuid.UUID] | None, start: datetime, end: datetime
) -> dict[uuid.UUID, int]:
    rows = await db.execute(
        select(Payment.branch_id, func.sum(Payment.amount))
        .where(_branch_filter(Payment.branch_id, branch_ids), Payment.created_at >= start, Payment.created_at < end)
        .group_by(Payment.branch_id)
    )
    return {b: int(s) for b, s in rows.all()}


async def revenue(db: AsyncSession, branch_ids: list[uuid.UUID] | None, days: int, offset: int = 0) -> int:
    """Выручка за последние `days` дней (offset — сдвиг назад для прошлого периода)."""
    end = now() - timedelta(days=offset)
    return sum((await revenue_by_branch(db, branch_ids, end - timedelta(days=days), end)).values())


async def paid_students(db: AsyncSession, branch_ids: list[uuid.UUID] | None, start: datetime, end: datetime) -> dict:
    rows = await db.execute(
        select(Payment.branch_id, func.count(func.distinct(Payment.student_id)))
        .where(_branch_filter(Payment.branch_id, branch_ids), Payment.created_at >= start, Payment.created_at < end)
        .group_by(Payment.branch_id)
    )
    return dict(rows.all())


async def daily_revenue(db: AsyncSession, branch_ids: list[uuid.UUID] | None, days: int) -> list[dict]:
    """Выручка по дням (местное время) — для графика."""
    local = func.date(func.timezone(TZ, Payment.created_at))
    start = now() - timedelta(days=days)
    rows = await db.execute(
        select(local, func.sum(Payment.amount))
        .where(_branch_filter(Payment.branch_id, branch_ids), Payment.created_at >= start)
        .group_by(local)
    )
    by_day = {d: int(s) for d, s in rows.all()}
    today = date.today()
    out = []
    for i in range(days - 1, -1, -1):
        d = today - timedelta(days=i)
        out.append({"label": d.strftime("%d.%m"), "revenue": by_day.get(d, 0)})
    return out


async def students_count(db: AsyncSession, branch_ids: list[uuid.UUID] | None, before: datetime | None = None) -> int:
    query = select(func.count()).where(User.role == "student", _branch_filter(User.branch_id, branch_ids))
    if before is not None:
        query = query.where(User.created_at < before)
    return await db.scalar(query)


async def weekly_growth(db: AsyncSession, branch_ids: list[uuid.UUID] | None, weeks: int = 12) -> list[dict]:
    """Сколько учеников было на конец каждой из последних недель."""
    out = []
    for i in range(weeks - 1, -1, -1):
        end = now() - timedelta(weeks=i)
        d = end.date()
        out.append({"label": f"{d.day} {MONTHS_RU[d.month - 1]}", "students": await students_count(db, branch_ids, end)})
    return out


async def weekly_registrations(db: AsyncSession, branch_ids: list[uuid.UUID] | None, weeks: int = 12) -> list[dict]:
    """Новые ученики по неделям."""
    growth = await weekly_growth(db, branch_ids, weeks + 1)
    return [{"label": g["label"], "value": g["students"] - p["students"]} for p, g in zip(growth, growth[1:], strict=False)]


async def student_progress(db: AsyncSession, branch_ids: list[uuid.UUID] | None) -> dict[uuid.UUID, tuple[uuid.UUID, int]]:
    """Ученик → (филиал, % пройденных уроков курса его группы). Без группы — не считаем."""
    students = (
        await db.execute(
            select(User.id, User.branch_id, Group.track_id)
            .join(Group, Group.id == User.group_id)
            .where(User.role == "student", _branch_filter(User.branch_id, branch_ids))
        )
    ).all()
    if not students:
        return {}
    track_ids = {t for _, _, t in students}
    totals = dict(
        (
            await db.execute(
                select(CourseModule.track_id, func.count(Lesson.id))
                .join(Lesson, Lesson.module_id == CourseModule.id)
                .where(CourseModule.track_id.in_(track_ids))
                .group_by(CourseModule.track_id)
            )
        ).all()
    )
    done = dict(
        (
            await db.execute(
                select(LessonProgress.user_id, func.count())
                .where(LessonProgress.user_id.in_([s for s, _, _ in students]), LessonProgress.completed_at.is_not(None))
                .group_by(LessonProgress.user_id)
            )
        ).all()
    )
    return {
        sid: (bid, round(done.get(sid, 0) / totals[tid] * 100) if totals.get(tid) else 0)
        for sid, bid, tid in students
    }


async def completion_by_branch(db: AsyncSession, branch_ids: list[uuid.UUID] | None) -> dict[uuid.UUID, int]:
    """Средний % прохождения курса учениками филиала."""
    per: dict[uuid.UUID, list[int]] = defaultdict(list)
    for bid, p in (await student_progress(db, branch_ids)).values():
        per[bid].append(p)
    return {b: round(sum(v) / len(v)) for b, v in per.items()}


async def completed_modules(db: AsyncSession, branch_ids: list[uuid.UUID] | None) -> int:
    """Сколько модулей ученики филиала прошли целиком."""
    sizes = dict((await db.execute(select(Lesson.module_id, func.count()).group_by(Lesson.module_id))).all())
    rows = await db.execute(
        select(LessonProgress.user_id, Lesson.module_id, func.count())
        .join(Lesson, Lesson.id == LessonProgress.lesson_id)
        .join(User, User.id == LessonProgress.user_id)
        .where(LessonProgress.completed_at.is_not(None), _branch_filter(User.branch_id, branch_ids))
        .group_by(LessonProgress.user_id, Lesson.module_id)
    )
    return sum(1 for _, m, n in rows.all() if n >= sizes.get(m, 10**9))


async def lessons_done(db: AsyncSession, branch_ids: list[uuid.UUID] | None) -> int:
    return await db.scalar(
        select(func.count())
        .select_from(LessonProgress)
        .join(User, User.id == LessonProgress.user_id)
        .where(LessonProgress.completed_at.is_not(None), _branch_filter(User.branch_id, branch_ids))
    )


async def active_students(db: AsyncSession, branch_ids: list[uuid.UUID] | None, days: int) -> int:
    """Ученики, которые занимались за последние `days` дней (проходили уроки или тесты)."""
    return await db.scalar(
        select(func.count(func.distinct(LessonProgress.user_id)))
        .join(User, User.id == LessonProgress.user_id)
        .where(LessonProgress.updated_at >= now() - timedelta(days=days), _branch_filter(User.branch_id, branch_ids))
    )


async def daily_active(db: AsyncSession, branch_ids: list[uuid.UUID] | None, days: int = 30) -> list[dict]:
    local = func.date(func.timezone(TZ, LessonProgress.updated_at))
    rows = await db.execute(
        select(local, func.count(func.distinct(LessonProgress.user_id)))
        .join(User, User.id == LessonProgress.user_id)
        .where(LessonProgress.updated_at >= now() - timedelta(days=days), _branch_filter(User.branch_id, branch_ids))
        .group_by(local)
    )
    by_day = dict(rows.all())
    today = date.today()
    return [
        {"label": (today - timedelta(days=i)).strftime("%d.%m"), "active": by_day.get(today - timedelta(days=i), 0)}
        for i in range(days - 1, -1, -1)
    ]


DAY_CODES = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]


def today_lesson(schedule: str, tz: str = TZ) -> dict | None:
    """«Вт/Чт/Сб · 16:30–18:30» → идёт ли сегодня и во сколько (по времени филиала)."""
    from zoneinfo import ZoneInfo

    parts = schedule.split(" · ")
    if len(parts) < 2 or "–" not in parts[1]:
        return None
    local_now = datetime.now(ZoneInfo(tz))
    if DAY_CODES[local_now.weekday()] not in parts[0].split("/"):
        return None
    start, end = (x.strip() for x in parts[1].split("–", 1))

    def at(hm: str) -> str | None:
        try:
            h, m = (int(x) for x in hm.split(":"))
        except ValueError:
            return None
        return local_now.replace(hour=h, minute=m, second=0, microsecond=0).astimezone(UTC).isoformat()

    starts, ends = at(start), at(end)
    if not starts or not ends:
        return None
    return {"from": start, "to": end, "startsAt": starts, "endsAt": ends}

