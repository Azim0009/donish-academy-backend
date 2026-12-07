"""Правила курсов, модулей и уроков."""

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.responses import ApiError
from app.modules.audit import service as audit
from app.modules.learning.models import CourseModule, Lesson, Track
from app.modules.learning.schemas import (
    CodeFiles,
    ExerciseData,
    LessonCreateIn,
    LessonOut,
    LessonSummary,
    LessonUpdateIn,
    ModuleCreateIn,
    ModuleOut,
    QuizQuestion,
    TrackCreateIn,
    TrackOut,
)
from app.modules.users.models import User


def not_found(what: str) -> ApiError:
    return ApiError(404, "ENTITY_NOT_FOUND", f"{what} не найден")


# ---------- Преобразование в ответ ----------
def _has_exercise(lesson: Lesson) -> bool:
    ex = lesson.exercise or {}
    return bool(ex.get("title") or ex.get("description"))


def lesson_summary(lesson: Lesson) -> LessonSummary:
    return LessonSummary(
        id=lesson.id,
        title=lesson.title,
        order=lesson.position,
        duration_minutes=lesson.duration_minutes,
        has_video=bool(lesson.video_url),
        has_exercise=_has_exercise(lesson),
        quiz_count=len(lesson.quiz or []),
    )


def module_out(module: CourseModule) -> ModuleOut:
    return ModuleOut(
        id=module.id,
        track_id=module.track_id,
        title=module.title,
        description=module.description,
        order=module.position,
        lessons_count=len(module.lessons),
        lessons=[lesson_summary(lesson) for lesson in module.lessons],
    )


async def tracks_out(db: AsyncSession, tracks: list[Track]) -> list[TrackOut]:
    """Курсы со счётчиками модулей и уроков — двумя запросами на все курсы."""
    ids = [t.id for t in tracks]
    modules = dict(
        (
            await db.execute(
                select(CourseModule.track_id, func.count())
                .where(CourseModule.track_id.in_(ids))
                .group_by(CourseModule.track_id)
            )
        ).all()
    )
    lessons = dict(
        (
            await db.execute(
                select(CourseModule.track_id, func.count(Lesson.id))
                .join(Lesson, Lesson.module_id == CourseModule.id)
                .where(CourseModule.track_id.in_(ids))
                .group_by(CourseModule.track_id)
            )
        ).all()
    )
    return [
        TrackOut(
            id=t.id,
            title=t.title,
            description=t.description,
            icon=t.icon,
            is_active=t.is_active,
            modules_count=modules.get(t.id, 0),
            lessons_count=lessons.get(t.id, 0),
            stack=t.stack or [],
        )
        for t in tracks
    ]


async def track_out(db: AsyncSession, track: Track) -> TrackOut:
    [out] = await tracks_out(db, [track])
    return out


# ---------- Курсы ----------
async def list_tracks(db: AsyncSession, *, only_active: bool) -> list[Track]:
    query = select(Track).order_by(Track.is_active.desc(), Track.created_at)
    if only_active:
        query = query.where(Track.is_active.is_(True))
    return list((await db.execute(query)).scalars())


async def get_track(db: AsyncSession, track_id: uuid.UUID, *, only_active: bool = False) -> Track:
    track = await db.get(Track, track_id)
    if track is None or (only_active and not track.is_active):
        raise not_found("Курс")
    return track


async def create_track(db: AsyncSession, actor: User, data: TrackCreateIn) -> Track:
    # новый курс выключен, пока его не наполнят и SuperAdmin не включит
    track = Track(title=data.title, description=data.description, icon="soon", is_active=False, stack=[])
    db.add(track)
    await db.flush()
    audit.record(db, actor, "Create", "Track", f"Создан курс «{track.title}»", branch=actor.branch, entity_id=track.id)
    await db.commit()
    await db.refresh(track)
    return track


async def set_active(db: AsyncSession, actor: User, track_id: uuid.UUID, active: bool) -> Track:
    track = await get_track(db, track_id)
    track.is_active = active
    what = "включён" if active else "выключен"
    audit.record(db, actor, "ChangeStatus", "Track", f"Курс «{track.title}» {what}", entity_id=track.id)
    await db.commit()
    await db.refresh(track)
    return track


# ---------- Модули ----------
async def list_modules(db: AsyncSession, track_id: uuid.UUID) -> list[CourseModule]:
    res = await db.execute(
        select(CourseModule).where(CourseModule.track_id == track_id).order_by(CourseModule.position)
    )
    return list(res.scalars())


async def get_module(db: AsyncSession, module_id: uuid.UUID) -> CourseModule:
    module = await db.get(CourseModule, module_id)
    if module is None:
        raise not_found("Модуль")
    return module


async def create_module(db: AsyncSession, actor: User, track_id: uuid.UUID, data: ModuleCreateIn) -> CourseModule:
    track = await get_track(db, track_id)
    last = await db.scalar(
        select(func.max(CourseModule.position)).where(CourseModule.track_id == track.id)
    )
    module = CourseModule(
        track_id=track.id, title=data.title, description=data.description, position=(last or 0) + 1
    )
    db.add(module)
    await db.flush()
    audit.record(
        db, actor, "Create", "Module", f"Модуль «{module.title}» в курсе «{track.title}»",
        branch=actor.branch, entity_id=module.id,
    )
    await db.commit()
    await db.refresh(module)
    return module


async def reorder_modules(db: AsyncSession, track_id: uuid.UUID, order: list[uuid.UUID]) -> None:
    """Новый порядок: в списке должны быть ВСЕ модули курса, каждый один раз."""
    await get_track(db, track_id)
    modules = {m.id: m for m in await list_modules(db, track_id)}
    if len(order) != len(set(order)) or set(order) != set(modules):
        raise ApiError(422, "VALIDATION_ERROR", "Порядок должен содержать все модули курса по одному разу")
    for index, module_id in enumerate(order, start=1):
        modules[module_id].position = index
    await db.commit()


# ---------- Уроки ----------
async def get_lesson(db: AsyncSession, lesson_id: uuid.UUID) -> Lesson:
    lesson = await db.get(Lesson, lesson_id)
    if lesson is None:
        raise not_found("Урок")
    return lesson


async def create_lesson(db: AsyncSession, actor: User, module_id: uuid.UUID, data: LessonCreateIn) -> Lesson:
    module = await get_module(db, module_id)
    last = await db.scalar(select(func.max(Lesson.position)).where(Lesson.module_id == module.id))
    lesson = Lesson(
        module_id=module.id,
        title=data.title,
        position=(last or 0) + 1,
        duration_minutes=data.duration_minutes,
        xp_reward=50,
        theory_content="",
        video_url="",
        example_code=CodeFiles().model_dump(),
        exercise=None,
        quiz=[],
    )
    db.add(lesson)
    await db.flush()
    audit.record(
        db, actor, "Create", "Lesson", f"Урок «{lesson.title}» в модуле «{module.title}»",
        branch=actor.branch, entity_id=lesson.id,
    )
    await db.commit()
    await db.refresh(lesson)
    return lesson


async def update_lesson(db: AsyncSession, actor: User, lesson_id: uuid.UUID, data: LessonUpdateIn) -> Lesson:
    lesson = await get_lesson(db, lesson_id)
    lesson.title = data.title
    lesson.duration_minutes = data.duration_minutes
    lesson.theory_content = data.theory_content
    lesson.video_url = data.video_url
    lesson.example_code = data.example_code.model_dump()
    lesson.exercise = data.exercise.model_dump(exclude={"id"}) if data.exercise else None
    lesson.quiz = [
        {**q.model_dump(), "id": q.id or uuid.uuid4().hex} for q in data.quiz
    ]
    audit.record(db, actor, "Update", "Lesson", f"Изменён урок «{lesson.title}»", branch=actor.branch, entity_id=lesson.id)
    await db.commit()
    await db.refresh(lesson)
    return lesson


async def _next_lesson_id(db: AsyncSession, lesson: Lesson) -> uuid.UUID | None:
    """Следующий урок модуля, а после последнего — первый урок следующего модуля."""
    module = await get_module(db, lesson.module_id)
    after = [x for x in module.lessons if x.position > lesson.position]
    if after:
        return after[0].id
    next_module = await db.scalar(
        select(CourseModule)
        .where(CourseModule.track_id == module.track_id, CourseModule.position > module.position)
        .order_by(CourseModule.position)
        .limit(1)
    )
    if next_module and next_module.lessons:
        return next_module.lessons[0].id
    return None


async def lesson_out(db: AsyncSession, lesson: Lesson) -> LessonOut:
    module = await get_module(db, lesson.module_id)
    exercise = None
    if lesson.exercise is not None:
        # id задания = id урока: по нему ученик отправит решение (этап 5)
        exercise = ExerciseData(**{**lesson.exercise, "id": str(lesson.id)})
    return LessonOut(
        id=lesson.id,
        module_id=module.id,
        module_title=module.title,
        track_id=module.track_id,
        title=lesson.title,
        order=lesson.position,
        theory_content=lesson.theory_content,
        video_url=lesson.video_url,
        example_code=CodeFiles(**(lesson.example_code or {})),
        duration_minutes=lesson.duration_minutes,
        xp_reward=lesson.xp_reward,
        exercise=exercise,
        quiz=[QuizQuestion(**q) for q in lesson.quiz or []],
        next_lesson_id=await _next_lesson_id(db, lesson),
    )
