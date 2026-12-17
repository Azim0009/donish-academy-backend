"""Правила курсов, модулей и уроков."""

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.responses import ApiError
from app.modules.audit import service as audit
from app.modules.learning.models import CourseModule, Lesson, LessonProgress, Track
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
    QuizResultOut,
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
async def list_tracks(db: AsyncSession, *, only_active: bool, branch_id: uuid.UUID | None) -> list[Track]:
    """branch_id = None — все курсы сети (SuperAdmin)."""
    query = select(Track).order_by(Track.is_active.desc(), Track.created_at)
    if only_active:
        query = query.where(Track.is_active.is_(True))
    if branch_id is not None:
        query = query.where(Track.branch_id == branch_id)
    return list((await db.execute(query)).scalars())


async def get_track(
    db: AsyncSession, track_id: uuid.UUID, *, only_active: bool = False, branch_id: uuid.UUID | None = None
) -> Track:
    """Курс чужого филиала — как будто его нет (404)."""
    track = await db.get(Track, track_id)
    if track is None or (only_active and not track.is_active):
        raise not_found("Курс")
    if branch_id is not None and track.branch_id != branch_id:
        raise not_found("Курс")
    return track


async def get_module_in_branch(db: AsyncSession, module_id: uuid.UUID, branch_id: uuid.UUID | None) -> CourseModule:
    module = await get_module(db, module_id)
    await get_track(db, module.track_id, branch_id=branch_id)
    return module


async def get_lesson_in_branch(db: AsyncSession, lesson_id: uuid.UUID, branch_id: uuid.UUID | None) -> Lesson:
    lesson = await get_lesson(db, lesson_id)
    await get_module_in_branch(db, lesson.module_id, branch_id)
    return lesson


async def create_track(db: AsyncSession, actor: User, data: TrackCreateIn) -> Track:
    # новый курс выключен, пока его не наполнят и SuperAdmin не включит
    track = Track(
        branch_id=actor.branch_id, title=data.title, description=data.description,
        icon="soon", is_active=False, stack=[],
    )
    db.add(track)
    await db.flush()
    audit.record(db, actor, "Create", "Track", f"Создан курс «{track.title}»", branch=actor.branch, entity_id=track.id)
    await db.commit()
    await db.refresh(track)
    return track


async def delete_track(db: AsyncSession, actor: User, track: Track) -> None:
    """Удалить курс со всеми модулями и уроками.

    Нельзя, если по курсу есть группы или ученики уже проходили уроки —
    иначе пропадёт их прогресс.
    """
    from app.modules.groups.models import Group  # здесь, чтобы не было круговых импортов

    if await db.scalar(select(func.count()).select_from(Group).where(Group.track_id == track.id)):
        raise ApiError(409, "CONFLICT", "По этому курсу есть группы. Сначала удалите группы")
    has_progress = await db.scalar(
        select(func.count())
        .select_from(LessonProgress)
        .join(Lesson, Lesson.id == LessonProgress.lesson_id)
        .join(CourseModule, CourseModule.id == Lesson.module_id)
        .where(CourseModule.track_id == track.id)
    )
    if has_progress:
        raise ApiError(409, "CONFLICT", "Ученики уже проходили этот курс — удалить нельзя")
    audit.record(db, actor, "Delete", "Track", f"Удалён курс «{track.title}»", branch=actor.branch, entity_id=track.id)
    await db.delete(track)  # модули и уроки удалятся вместе с курсом
    await db.commit()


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


# ---------- Задания и тесты (задача 4.2) ----------
# тест считается сданным, если правильных ответов не меньше 60 %
QUIZ_PASS_SHARE = 0.6


def _bad(field: str, message: str) -> ApiError:
    return ApiError(422, "VALIDATION_ERROR", message, {field: message})


def clean_exercise(exercise: ExerciseData | None) -> dict | None:
    """Пустое задание = задания нет. Начатое задание должно быть заполнено."""
    if exercise is None:
        return None
    exercise.criteria = [c.strip() for c in exercise.criteria if c.strip()]
    if not exercise.title.strip() and not exercise.description.strip() and not exercise.criteria:
        return None
    if len(exercise.title.strip()) < 2:
        raise _bad("exercise.title", "Задание: введите название")
    if not exercise.description.strip():
        raise _bad("exercise.description", "Задание: опишите, что нужно сделать")
    return exercise.model_dump(exclude={"id"})


def clean_quiz(quiz: list[QuizQuestion]) -> list[dict]:
    """Каждый вопрос: есть текст, минимум 2 варианта, отмечен правильный.

    Пустые варианты убираем (в редакторе их 4, не все обязательны)
    и пересчитываем номер правильного ответа.
    """
    result = []
    for n, q in enumerate(quiz, start=1):
        field = f"quiz.{n - 1}"
        if q.type != "single_choice":
            raise _bad(field, f"Вопрос {n}: пока поддерживается только выбор одного ответа")
        if not q.question.strip():
            raise _bad(field, f"Вопрос {n}: введите текст вопроса")
        idx = q.correct_answer_index
        if idx is None or not 0 <= idx < len(q.options) or not q.options[idx].strip():
            raise _bad(field, f"Вопрос {n}: отметьте правильный ответ")
        options, correct = [], 0
        for i, option in enumerate(q.options):
            if option.strip():
                if i == idx:
                    correct = len(options)
                options.append(option.strip())
        if len(options) < 2:
            raise _bad(field, f"Вопрос {n}: нужно минимум 2 варианта ответа")
        if len(set(options)) != len(options):
            raise _bad(field, f"Вопрос {n}: варианты ответа повторяются")
        result.append(
            {
                "id": q.id or uuid.uuid4().hex,
                "type": q.type,
                "question": q.question.strip(),
                "options": options,
                "correct_answer_index": correct,
            }
        )
    return result


def check_quiz(lesson: Lesson, answers: dict[str, int]) -> QuizResultOut:
    """Проверка теста на сервере: ученик не может подсмотреть ответы заранее."""
    quiz = lesson.quiz or []
    if not quiz:
        raise ApiError(422, "VALIDATION_ERROR", "В этом уроке нет теста")
    correct = {q["id"]: q["correct_answer_index"] for q in quiz}
    if set(answers) != set(correct):
        raise ApiError(422, "VALIDATION_ERROR", "Ответьте на все вопросы теста")
    right = {qid: answers[qid] == ok for qid, ok in correct.items()}
    score = sum(right.values())
    passed = score / len(quiz) >= QUIZ_PASS_SHARE
    return QuizResultOut(
        score=score,
        total=len(quiz),
        passed=passed,
        right=right,
        correct=correct if passed else {},
    )


async def update_lesson(db: AsyncSession, actor: User, lesson_id: uuid.UUID, data: LessonUpdateIn) -> Lesson:
    lesson = await get_lesson(db, lesson_id)
    # сначала проверяем задание и тест — если ошибка, урок не меняется
    exercise = clean_exercise(data.exercise)
    quiz = clean_quiz(data.quiz)
    lesson.title = data.title
    lesson.duration_minutes = data.duration_minutes
    lesson.theory_content = data.theory_content
    lesson.video_url = data.video_url
    lesson.example_code = data.example_code.model_dump()
    lesson.exercise = exercise
    lesson.quiz = quiz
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
    # задания нет — отдаём пустое: фронтенд (редактор урока) ждёт объект, а не null.
    # Пустое задание при сохранении снова станет «задания нет» (clean_exercise).
    # id задания = id урока: по нему ученик отправит решение (этап 5)
    exercise = ExerciseData(**{**(lesson.exercise or {}), "id": str(lesson.id)})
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
