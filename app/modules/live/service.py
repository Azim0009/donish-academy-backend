"""Правила онлайн-уроков."""

import uuid
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.responses import ApiError
from app.modules.branches.models import Branch
from app.modules.groups import service as groups
from app.modules.groups.models import Group
from app.modules.learning.models import CourseModule, Lesson, Track
from app.modules.live.models import LiveSession
from app.modules.live.schemas import (
    CourseLessonOut,
    LiveSessionIn,
    LiveSessionOut,
    LiveSessionPatch,
    detect_provider,
)
from app.modules.notifications.service import link_for, notify
from app.modules.users.models import User


def bad(message: str) -> ApiError:
    return ApiError(422, "VALIDATION_ERROR", message)


async def course_lessons(db: AsyncSession, track_ids: set[uuid.UUID]) -> list[CourseLessonOut]:
    """Уроки курсов по порядку с номером в курсе: 1, 2, … 36."""
    result: list[CourseLessonOut] = []
    for track_id in track_ids:
        track = await db.get(Track, track_id)
        modules = (
            await db.execute(
                select(CourseModule).where(CourseModule.track_id == track_id).order_by(CourseModule.position)
            )
        ).scalars()
        number = 0
        for m in modules:
            for lesson in m.lessons:
                number += 1
                result.append(
                    CourseLessonOut(
                        id=lesson.id, title=lesson.title, number=number, module_title=m.title,
                        track_title=track.title if track else "",
                    )
                )
    return result


async def sessions_out(db: AsyncSession, sessions: list[LiveSession]) -> list[LiveSessionOut]:
    if not sessions:
        return []
    group_map = {g.id: g for g in (await db.execute(select(Group).where(Group.id.in_({s.group_id for s in sessions})))).scalars()}
    mentors = {
        u.id: u.name
        for u in (
            await db.execute(select(User).where(User.id.in_({g.mentor_id for g in group_map.values() if g.mentor_id})))
        ).scalars()
    }
    lessons = {
        x.id: x for x in await course_lessons(db, {g.track_id for g in group_map.values()})
    }
    out = []
    for s in sessions:
        g = group_map[s.group_id]
        lesson = lessons[s.lesson_id]
        out.append(
            LiveSessionOut(
                id=s.id,
                group_id=g.id,
                group_name=g.name,
                lesson_id=lesson.id,
                lesson_title=lesson.title,
                lesson_order=lesson.number,
                module_title=lesson.module_title,
                mentor_name=mentors.get(g.mentor_id, "—"),
                starts_at=s.starts_at,
                duration_minutes=s.duration_minutes,
                join_url=s.join_url,
                provider=s.provider,
                recording_url=s.recording_url,
                is_cancelled=s.is_cancelled,
            )
        )
    return out


async def mentor_sessions(db: AsyncSession, mentor: User) -> list[LiveSession]:
    ids = [g.id for g in await groups.list_mentor_groups(db, mentor)]
    if not ids:
        return []
    res = await db.execute(
        select(LiveSession).where(LiveSession.group_id.in_(ids)).order_by(LiveSession.starts_at)
    )
    return list(res.scalars())


async def group_sessions(db: AsyncSession, group_id: uuid.UUID) -> list[LiveSession]:
    """Расписание группы для ученика: без отменённых."""
    res = await db.execute(
        select(LiveSession)
        .where(LiveSession.group_id == group_id, LiveSession.is_cancelled.is_(False))
        .order_by(LiveSession.starts_at)
    )
    return list(res.scalars())


async def _check(db: AsyncSession, mentor: User, group_id: uuid.UUID, lesson_id: uuid.UUID) -> Group:
    """Группа — своя и онлайн; урок — из курса этой группы."""
    group = await groups.get_for_mentor(db, mentor, group_id)
    if group.format == "offline":
        raise bad("Группа занимается офлайн — онлайн-урок не нужен")
    lesson = await db.get(Lesson, lesson_id)
    module = await db.get(CourseModule, lesson.module_id) if lesson else None
    if module is None or module.track_id != group.track_id:
        raise bad("Этот урок не из курса группы")
    return group


async def create(db: AsyncSession, mentor: User, data: LiveSessionIn) -> LiveSession:
    group = await _check(db, mentor, data.group_id, data.lesson_id)
    session = LiveSession(
        group_id=data.group_id,
        lesson_id=data.lesson_id,
        starts_at=data.starts_at,
        duration_minutes=data.duration_minutes,
        join_url=data.join_url,
        provider=detect_provider(data.join_url),
        recording_url=data.recording_url,
        is_cancelled=False,
    )
    db.add(session)
    lesson = await db.get(Lesson, data.lesson_id)
    students = (await db.execute(select(User.id).where(User.group_id == group.id, User.role == "student"))).scalars()
    branch = await db.get(Branch, group.branch_id)
    tz = ZoneInfo(branch.time_zone if branch and branch.time_zone else "Asia/Dushanbe")
    when = data.starts_at.astimezone(tz).strftime("%d.%m в %H:%M")
    notify(db, list(students), "Онлайн-урок", f"{lesson.title if lesson else 'Урок'} — {when}",
           link=link_for("student", "live"))
    await db.commit()
    await db.refresh(session)
    return session


async def get_own(db: AsyncSession, mentor: User, session_id: uuid.UUID) -> LiveSession:
    session = await db.get(LiveSession, session_id)
    if session is None:
        raise ApiError(404, "ENTITY_NOT_FOUND", "Онлайн-урок не найден")
    await groups.get_for_mentor(db, mentor, session.group_id)  # только свои группы
    return session


async def update(db: AsyncSession, mentor: User, session: LiveSession, data: LiveSessionPatch) -> LiveSession:
    group_id = data.group_id or session.group_id
    lesson_id = data.lesson_id or session.lesson_id
    if data.group_id or data.lesson_id:
        await _check(db, mentor, group_id, lesson_id)
    session.group_id, session.lesson_id = group_id, lesson_id
    if data.starts_at:
        session.starts_at = data.starts_at
    if data.duration_minutes:
        session.duration_minutes = data.duration_minutes
    if data.join_url:
        session.join_url = data.join_url
        session.provider = detect_provider(data.join_url)
    if "recording_url" in data.model_fields_set:
        session.recording_url = data.recording_url
    if data.is_cancelled is not None:
        session.is_cancelled = data.is_cancelled
    await db.commit()
    await db.refresh(session)
    return session


async def for_lesson(db: AsyncSession, user: User, lesson_id: uuid.UUID) -> LiveSessionOut | None:
    """Онлайн-урок группы ученика по этому уроку (последний назначенный)."""
    if user.group_id is None:
        return None
    session = await db.scalar(
        select(LiveSession)
        .where(
            LiveSession.group_id == user.group_id,
            LiveSession.lesson_id == lesson_id,
            LiveSession.is_cancelled.is_(False),
        )
        .order_by(LiveSession.starts_at.desc())
        .limit(1)
    )
    if session is None:
        return None
    [out] = await sessions_out(db, [session])
    return out
