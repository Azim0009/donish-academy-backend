"""Правила групп: создание директором, ученики группы, прогресс для ментора."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.search import like_pattern
from app.core.deps import ensure_branch
from app.core.responses import ApiError
from app.modules.audit import service as audit
from app.modules.groups.models import Group
from app.modules.groups.schemas import (
    GroupCreateIn,
    GroupUpdateIn,
    GroupMember,
    GroupOut,
    ModuleProgress,
)
from app.modules.learning.models import CourseModule, LessonProgress, Track
from app.modules.assessment.service import pending_by_group
from app.modules.requests.service import pending_group_deletes
from app.modules.users.models import User


def not_found() -> ApiError:
    return ApiError(404, "ENTITY_NOT_FOUND", "Группа не найдена")


def _room(format_: str, room: str | None) -> str | None:
    """Офлайн-группе нужен кабинет или адрес, онлайн-группе — нет."""
    if format_ == "offline":
        if not (room or "").strip():
            message = "Для офлайн-группы укажите кабинет или адрес"
            raise ApiError(422, "VALIDATION_ERROR", message, {"room": message})
        return room.strip()
    return None


# ---------- Прогресс учеников (для списков ментора и директора) ----------
class TrackStats:
    """Уроки курса и прогресс учеников по ним — несколькими запросами на всех сразу."""

    def __init__(self, modules: list[CourseModule], rows: list[LessonProgress]):
        self.modules = modules
        self.lesson_module = {lesson.id: m.id for m in modules for lesson in m.lessons}
        self.total = len(self.lesson_module)
        self.done: dict[uuid.UUID, set[uuid.UUID]] = {}
        self.quiz: dict[uuid.UUID, list[float]] = {}
        for r in rows:
            if r.lesson_id not in self.lesson_module:
                continue
            if r.completed_at:
                self.done.setdefault(r.user_id, set()).add(r.lesson_id)
            if r.quiz_total:
                self.quiz.setdefault(r.user_id, []).append(r.quiz_score / r.quiz_total)

    def percent(self, user_id: uuid.UUID) -> int:
        return round(len(self.done.get(user_id, ())) / self.total * 100) if self.total else 0

    def quiz_average(self, user_id: uuid.UUID) -> int:
        scores = self.quiz.get(user_id)
        return round(sum(scores) / len(scores) * 100) if scores else 0

    def current_module(self, user_id: uuid.UUID) -> str:
        done = self.done.get(user_id, set())
        for m in self.modules:
            if any(lesson.id not in done for lesson in m.lessons):
                return m.title
        return self.modules[-1].title if self.modules else ""

    def by_module(self, user_id: uuid.UUID, rows: dict) -> list[ModuleProgress]:
        done = self.done.get(user_id, set())
        result = []
        for m in self.modules:
            scores = [
                rows[x.id].quiz_score / rows[x.id].quiz_total
                for x in m.lessons
                if x.id in rows and rows[x.id].quiz_total
            ]
            result.append(
                ModuleProgress(
                    id=m.id,
                    title=m.title,
                    lessons_count=len(m.lessons),
                    completed_lessons=sum(1 for x in m.lessons if x.id in done),
                    quiz_score=round(sum(scores) / len(scores) * 100) if scores else None,
                )
            )
        return result


async def track_stats(db: AsyncSession, track_id: uuid.UUID, user_ids: list[uuid.UUID]) -> TrackStats:
    modules = list(
        (
            await db.execute(
                select(CourseModule).where(CourseModule.track_id == track_id).order_by(CourseModule.position)
            )
        ).scalars()
    )
    rows = []
    if user_ids:
        rows = list(
            (await db.execute(select(LessonProgress).where(LessonProgress.user_id.in_(user_ids)))).scalars()
        )
    return TrackStats(modules, rows)


# ---------- Группы ----------
async def members_of(db: AsyncSession, group_ids: list[uuid.UUID]) -> list[User]:
    if not group_ids:
        return []
    res = await db.execute(
        select(User).where(User.group_id.in_(group_ids), User.role == "student").order_by(User.name)
    )
    return list(res.scalars())


async def groups_out(db: AsyncSession, groups: list[Group]) -> list[GroupOut]:
    """Группы со счётчиками: курс, ментор, ученики, средний прогресс."""
    members = await members_of(db, [g.id for g in groups])
    tracks = {t.id: t for t in (await db.execute(select(Track).where(Track.id.in_({g.track_id for g in groups})))).scalars()}
    mentors = {
        u.id: u
        for u in (
            await db.execute(select(User).where(User.id.in_({g.mentor_id for g in groups if g.mentor_id})))
        ).scalars()
    }
    stats = {tid: await track_stats(db, tid, [m.id for m in members]) for tid in tracks}
    delete_requested = await pending_group_deletes(db, [g.id for g in groups])
    pending = await pending_by_group(db, [g.id for g in groups])
    result = []
    for g in groups:
        mine = [m for m in members if m.group_id == g.id]
        st = stats[g.track_id]
        avg = round(sum(st.percent(m.id) for m in mine) / len(mine)) if mine else 0
        result.append(
            GroupOut(
                id=g.id,
                branch_id=g.branch_id,
                track_id=g.track_id,
                track_title=tracks[g.track_id].title,
                name=g.name,
                schedule=g.schedule,
                format=g.format,
                room=g.room,
                ai_mentor=g.ai_mentor,
                ai_hints_only=g.ai_hints_only,
                mentor_id=g.mentor_id,
                mentor_name=mentors[g.mentor_id].name if g.mentor_id in mentors else None,
                students_count=len(mine),
                capacity=g.capacity,
                avg_progress=avg,
                start_date=g.start_date,
                delete_requested=g.id in delete_requested,
                pending_reviews=pending.get(g.id, 0),
            )
        )
    return result


async def group_out(db: AsyncSession, group: Group) -> GroupOut:
    [out] = await groups_out(db, [group])
    return out


async def member_rows(db: AsyncSession, group: Group) -> list[GroupMember]:
    members = await members_of(db, [group.id])
    st = await track_stats(db, group.track_id, [m.id for m in members])
    return [
        GroupMember(
            id=m.id,
            name=m.name,
            email=m.email,
            progress=st.percent(m.id),
            xp=m.xp,
            current_module=st.current_module(m.id),
            quiz_average=st.quiz_average(m.id),
            last_active_at=m.last_active_at or m.created_at,
            is_blocked=m.is_blocked,
        )
        for m in members
    ]


async def list_branch_groups(db: AsyncSession, branch_id: uuid.UUID, search: str | None) -> list[Group]:
    query = select(Group).where(Group.branch_id == branch_id).order_by(Group.name)
    if search:
        like = like_pattern(search)
        mentors = select(User.id).where(User.name.ilike(like))
        query = query.where(or_(Group.name.ilike(like), Group.mentor_id.in_(mentors)))
    return list((await db.execute(query)).scalars())


async def list_mentor_groups(db: AsyncSession, mentor: User) -> list[Group]:
    res = await db.execute(select(Group).where(Group.mentor_id == mentor.id).order_by(Group.name))
    return list(res.scalars())


async def get_group(db: AsyncSession, group_id: uuid.UUID) -> Group:
    group = await db.get(Group, group_id)
    if group is None:
        raise not_found()
    return group


async def get_for_director(db: AsyncSession, director: User, group_id: uuid.UUID) -> Group:
    group = await get_group(db, group_id)
    ensure_branch(director, group.branch_id)
    return group


async def get_for_mentor(db: AsyncSession, mentor: User, group_id: uuid.UUID) -> Group:
    """Ментор видит только свои группы."""
    group = await get_group(db, group_id)
    if group.mentor_id != mentor.id:
        raise ApiError(403, "FORBIDDEN", "Это не ваша группа")
    return group


async def _check_mentor(db: AsyncSession, director: User, mentor_id: uuid.UUID | None) -> None:
    if mentor_id is None:
        return
    mentor = await db.get(User, mentor_id)
    if mentor is None or mentor.branch_id != director.branch_id or "mentor" not in mentor.all_roles:
        message = "Выберите ментора своего филиала"
        raise ApiError(422, "VALIDATION_ERROR", message, {"mentorId": message})


async def _default_track(db: AsyncSession, branch_id: uuid.UUID) -> Track:
    track = await db.scalar(
        select(Track)
        .where(Track.is_active.is_(True), Track.branch_id == branch_id)
        .order_by(Track.created_at)
        .limit(1)
    )
    if track is None:
        raise ApiError(422, "VALIDATION_ERROR", "Нет включённого курса для группы")
    return track


async def create_group(db: AsyncSession, director: User, data: GroupCreateIn) -> Group:
    room = _room(data.format, data.room)
    await _check_mentor(db, director, data.mentor_id)
    if data.track_id:
        track = await db.get(Track, data.track_id)
        # только включённый курс своего филиала
        if track is None or not track.is_active or track.branch_id != director.branch_id:
            raise ApiError(422, "VALIDATION_ERROR", "Этот курс выключен или не найден")
    else:
        track = await _default_track(db, director.branch_id)
    group = Group(
        branch_id=director.branch_id,
        track_id=track.id,
        mentor_id=data.mentor_id,
        name=data.name,
        schedule=data.schedule,
        format=data.format,
        room=room,
        capacity=data.capacity,
        start_date=data.start_date or datetime.now(UTC).date(),
        ai_mentor=False,
        ai_hints_only=True,
    )
    db.add(group)
    await db.flush()
    audit.record(
        db, director, "Create", "Group", f"Создана группа {group.name}", branch=director.branch, entity_id=group.id
    )
    await db.commit()
    await db.refresh(group)
    return group


async def update_group(db: AsyncSession, director: User, group: Group, data: GroupUpdateIn) -> Group:
    """Название, ментор, формат. Курс группы не меняется."""
    changes = []
    if data.name is not None and data.name != group.name:
        changes.append(f"название «{group.name}» → «{data.name}»")
        group.name = data.name
    if data.mentor_id is not None and data.mentor_id != group.mentor_id:
        await _check_mentor(db, director, data.mentor_id)
        group.mentor_id = data.mentor_id
        changes.append("новый ментор")
    if data.format is not None:
        group.room = _room(data.format, data.room)
        group.format = data.format
        changes.append(f"формат {data.format}")
    if changes:
        audit.record(
            db, director, "Update", "Group", f"Группа {group.name}: " + ", ".join(changes),
            branch=director.branch, entity_id=group.id,
        )
    await db.commit()
    await db.refresh(group)
    return group


async def put_student_in_group(db: AsyncSession, director: User, student: User, group_id: uuid.UUID) -> None:
    """Ученик в группу своего филиала, если есть свободные места."""
    group = await get_for_director(db, director, group_id)
    others = [User.group_id == group.id, User.role == "student"]
    if student.id is not None:  # новый ученик ещё без id — он сам себя не считает
        others.append(User.id != student.id)
    count = await db.scalar(select(func.count()).where(*others))
    if count >= group.capacity:
        raise ApiError(409, "CONFLICT", f"В группе {group.name} нет свободных мест")
    student.group_id = group.id


async def set_ai(db: AsyncSession, group: Group, ai_mentor: bool | None, hints_only: bool | None) -> Group:
    if ai_mentor is not None:
        group.ai_mentor = ai_mentor
    if hints_only is not None:
        group.ai_hints_only = hints_only
    await db.commit()
    await db.refresh(group)
    return group


async def student_progress_rows(db: AsyncSession, student: User) -> dict:
    rows = (await db.execute(select(LessonProgress).where(LessonProgress.user_id == student.id))).scalars()
    return {r.lesson_id: r for r in rows}

