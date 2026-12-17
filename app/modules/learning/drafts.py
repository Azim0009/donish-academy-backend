"""Черновики ментора (этап C): новые модули и уроки, правки принятых уроков.

Пока директор не принял — ученики черновиков не видят: настоящие таблицы (модули, уроки)
не меняются, всё лежит в module_drafts / lesson_drafts. Одобрение — этап D.
"""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.responses import ApiError
from app.modules.audit import service as audit
from app.modules.groups import service as groups
from app.modules.learning import service as s
from app.modules.learning.models import CourseModule, Lesson, LessonDraft, ModuleDraft, Track
from app.modules.learning.schemas import (
    BuilderLessonOut,
    BuilderModuleOut,
    BuilderTrackOut,
    CodeFiles,
    ExerciseData,
    LessonCreateIn,
    LessonOut,
    LessonUpdateIn,
    ModuleCreateIn,
    QuizQuestion,
)
from app.modules.notifications.service import notify
from app.modules.users.models import User

OPEN = ("draft", "returned")  # ментор ещё может отправить


# ---------- Доступ ----------
async def mentor_track_ids(db: AsyncSession, mentor: User) -> set[uuid.UUID]:
    return {g.track_id for g in await groups.list_mentor_groups(db, mentor)}


async def ensure_track(db: AsyncSession, mentor: User, track_id: uuid.UUID) -> Track:
    """Курс, который идёт в одной из групп ментора. Чужой — 403."""
    if track_id not in await mentor_track_ids(db, mentor):
        raise ApiError(403, "FORBIDDEN", "Этот курс не идёт в ваших группах")
    return await s.get_track(db, track_id)


def ensure_can_create(mentor: User) -> None:
    """Без доступа от директора ментор не создаёт, не правит и не отправляет уроки (только смотрит)."""
    if not mentor.can_create_lessons:
        raise ApiError(403, "FORBIDDEN", "Директор не дал вам доступ к созданию и правке уроков")


# ---------- Конструктор ----------
async def builder(db: AsyncSession, mentor: User) -> list[BuilderTrackOut]:
    out = []
    for track_id in sorted(await mentor_track_ids(db, mentor), key=str):
        track = await s.get_track(db, track_id)
        drafts = list((await db.execute(select(LessonDraft).where(LessonDraft.track_id == track_id))).scalars())
        new_modules = list(
            (
                await db.execute(
                    select(ModuleDraft).where(ModuleDraft.track_id == track_id).order_by(ModuleDraft.created_at)
                )
            ).scalars()
        )
        edits = {d.lesson_id: d for d in drafts if d.lesson_id}
        new_in = {}
        for d in drafts:
            if d.module_id:
                new_in.setdefault(d.module_id, []).append(d)
        modules: list[BuilderModuleOut] = []
        for m in await s.list_modules(db, track_id):
            lessons = []
            for lesson in m.lessons:
                edit = edits.get(lesson.id)
                lessons.append(BuilderLessonOut(
                    id=lesson.id, kind="lesson", title=edit.title if edit else lesson.title, order=lesson.position,
                    status=edit.status if edit else "approved", has_changes=edit is not None,
                    comment=edit.comment if edit else "",
                ))
            for i, d in enumerate(sorted(new_in.get(m.id, []), key=lambda x: x.created_at), start=len(m.lessons) + 1):
                lessons.append(BuilderLessonOut(id=d.id, kind="draft", title=d.title, order=i, status=d.status, comment=d.comment))
            modules.append(BuilderModuleOut(
                id=m.id, kind="module", title=m.title, description=m.description, order=m.position,
                status="approved", lessons=lessons,
            ))
        for i, dm in enumerate(new_modules, start=len(modules) + 1):
            modules.append(BuilderModuleOut(
                id=dm.id, kind="draft", title=dm.title, description=dm.description, order=i,
                status=dm.status, comment=dm.comment,
                lessons=[
                    BuilderLessonOut(id=d.id, kind="draft", title=d.title, order=n, status=d.status, comment=d.comment)
                    for n, d in enumerate(dm.lessons, start=1)
                ],
            ))
        everything = [*drafts, *new_modules]
        out.append(BuilderTrackOut(
            id=track.id, title=track.title, can_create=bool(mentor.can_create_lessons),
            to_send=sum(1 for x in everything if x.status in OPEN),
            pending=sum(1 for x in everything if x.status == "pending"),
            modules=modules,
        ))
    return out


# ---------- Новый модуль и новый урок ----------
async def add_module(db: AsyncSession, mentor: User, track_id: uuid.UUID, data: ModuleCreateIn) -> ModuleDraft:
    ensure_can_create(mentor)
    track = await ensure_track(db, mentor, track_id)
    draft = ModuleDraft(track_id=track.id, author_id=mentor.id, title=data.title, description=data.description,
                        status="draft", comment="")
    db.add(draft)
    await db.flush()
    audit.record(db, mentor, "Create", "Module", f"Черновик модуля «{draft.title}» в курсе «{track.title}»",
                 branch=mentor.branch, entity_id=draft.id)
    await db.commit()
    await db.refresh(draft)
    return draft


async def add_lesson(db: AsyncSession, mentor: User, module_id: uuid.UUID, data: LessonCreateIn) -> LessonDraft:
    """module_id — принятый модуль или черновик модуля ментора."""
    ensure_can_create(mentor)
    module = await db.get(CourseModule, module_id)
    draft_module = None if module else await db.get(ModuleDraft, module_id)
    if module is None and draft_module is None:
        raise s.not_found("Модуль")
    track_id = module.track_id if module else draft_module.track_id
    await ensure_track(db, mentor, track_id)
    draft = LessonDraft(
        track_id=track_id, author_id=mentor.id,
        module_id=module.id if module else None, draft_module_id=draft_module.id if draft_module else None,
        title=data.title, duration_minutes=data.duration_minutes, theory_content="", video_url="",
        example_code=CodeFiles().model_dump(), exercise=None, quiz=[], status="draft", comment="",
    )
    db.add(draft)
    await db.flush()
    audit.record(db, mentor, "Create", "Lesson", f"Черновик урока «{draft.title}»", branch=mentor.branch, entity_id=draft.id)
    await db.commit()
    await db.refresh(draft)
    return draft


# ---------- Содержимое урока ----------
def _fill(draft: LessonDraft, data: LessonUpdateIn) -> None:
    """Проверяем задание и тест (как у директора) и кладём в черновик. Возврат на правку — снова «черновик»."""
    exercise = s.clean_exercise(data.exercise)
    quiz = s.clean_quiz(data.quiz)
    draft.title = data.title
    draft.duration_minutes = data.duration_minutes
    draft.theory_content = data.theory_content
    draft.video_url = data.video_url
    draft.example_code = data.example_code.model_dump()
    draft.exercise = exercise
    draft.quiz = quiz
    draft.status = "draft"


def _out(draft: LessonDraft, *, lesson_id: uuid.UUID, module_id: uuid.UUID, module_title: str,
         order: int, is_draft: bool) -> LessonOut:
    return LessonOut(
        id=lesson_id, module_id=module_id, module_title=module_title, track_id=draft.track_id,
        title=draft.title, order=order, theory_content=draft.theory_content, video_url=draft.video_url,
        example_code=CodeFiles(**(draft.example_code or {})), duration_minutes=draft.duration_minutes,
        xp_reward=50, exercise=ExerciseData(**{**(draft.exercise or {}), "id": str(lesson_id)}),
        quiz=[QuizQuestion(**q) for q in draft.quiz or []], next_lesson_id=None,
        review_status=draft.status, review_comment=draft.comment, is_draft=is_draft,
    )


async def lesson_for_mentor(db: AsyncSession, lesson: Lesson) -> LessonOut:
    """Принятый урок; если ментор его правит — показываем правку (ученики видят старое)."""
    edit = await db.scalar(select(LessonDraft).where(LessonDraft.lesson_id == lesson.id))
    if edit is None:
        return await s.lesson_out(db, lesson)
    module = await s.get_module(db, lesson.module_id)
    return _out(edit, lesson_id=lesson.id, module_id=module.id, module_title=module.title,
                order=lesson.position, is_draft=False)


async def save_lesson_edit(db: AsyncSession, mentor: User, lesson: Lesson, data: LessonUpdateIn) -> LessonOut:
    """Правка принятого урока — в черновик. Урок у учеников не меняется до «Принято»."""
    ensure_can_create(mentor)
    module = await s.get_module(db, lesson.module_id)
    edit = await db.scalar(select(LessonDraft).where(LessonDraft.lesson_id == lesson.id))
    if edit is None:
        edit = LessonDraft(track_id=module.track_id, lesson_id=lesson.id, comment="")
        db.add(edit)
    edit.author_id = mentor.id
    _fill(edit, data)
    audit.record(db, mentor, "Update", "Lesson", f"Правка урока «{lesson.title}» (на проверку)",
                 branch=mentor.branch, entity_id=lesson.id)
    await db.commit()
    await db.refresh(edit)
    return await lesson_for_mentor(db, lesson)


async def get_draft(db: AsyncSession, mentor: User, draft_id: uuid.UUID) -> LessonDraft:
    draft = await db.get(LessonDraft, draft_id)
    if draft is None or draft.lesson_id is not None:
        raise s.not_found("Урок")
    await ensure_track(db, mentor, draft.track_id)
    return draft


async def draft_out(db: AsyncSession, draft: LessonDraft) -> LessonOut:
    if draft.module_id:
        module = await s.get_module(db, draft.module_id)
        module_id, title = module.id, module.title
    else:
        dm = await db.get(ModuleDraft, draft.draft_module_id)
        module_id, title = dm.id, dm.title
    return _out(draft, lesson_id=draft.id, module_id=module_id, module_title=title, order=0, is_draft=True)


async def save_draft(db: AsyncSession, mentor: User, draft: LessonDraft, data: LessonUpdateIn) -> LessonOut:
    ensure_can_create(mentor)
    draft.author_id = mentor.id
    _fill(draft, data)
    await db.commit()
    await db.refresh(draft)
    return await draft_out(db, draft)


async def delete_draft_lesson(db: AsyncSession, mentor: User, draft_id: uuid.UUID) -> None:
    """Удалить новый урок-черновик или отменить правку принятого урока."""
    draft = await db.get(LessonDraft, draft_id)
    if draft is None:
        draft = await db.scalar(select(LessonDraft).where(LessonDraft.lesson_id == draft_id))
    if draft is None:
        raise s.not_found("Урок")
    await ensure_track(db, mentor, draft.track_id)
    await db.delete(draft)
    await db.commit()


async def delete_draft_module(db: AsyncSession, mentor: User, module_id: uuid.UUID) -> None:
    draft = await db.get(ModuleDraft, module_id)
    if draft is None:
        raise s.not_found("Модуль")
    await ensure_track(db, mentor, draft.track_id)
    await db.delete(draft)
    await db.commit()


# ---------- Отправить на проверку ----------
async def submit(db: AsyncSession, mentor: User, track_id: uuid.UUID) -> int:
    ensure_can_create(mentor)
    track = await ensure_track(db, mentor, track_id)
    items = [
        *(await db.execute(select(ModuleDraft).where(ModuleDraft.track_id == track.id, ModuleDraft.status.in_(OPEN)))).scalars(),
        *(await db.execute(select(LessonDraft).where(LessonDraft.track_id == track.id, LessonDraft.status.in_(OPEN)))).scalars(),
    ]
    if not items:
        raise ApiError(422, "VALIDATION_ERROR", "Нечего отправлять: нет новых уроков или правок")
    for x in items:
        x.status = "pending"
    directors = list(
        (await db.execute(select(User.id).where(User.branch_id == track.branch_id, User.role == "director"))).scalars()
    )
    notify(
        db, directors, "Уроки на проверку",
        f"{mentor.name} отправил(а) на проверку курс «{track.title}»: {len(items)} шт.",
        kind="info", link="/director/review",
    )
    audit.record(db, mentor, "Update", "Lesson", f"Отправлено на проверку: «{track.title}», {len(items)} шт.",
                 branch=mentor.branch, entity_id=track.id)
    await db.commit()
    return len(items)
