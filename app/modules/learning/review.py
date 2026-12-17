"""Проверка директором (этап D): уроки ментора принимаются или возвращаются по модулям (месяцам).

«Принято» переносит черновики в настоящие модули и уроки — ученики видят новое.
«Вернуть» оставляет черновики у ментора со статусом returned и комментарием директора.
"""

import uuid

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.responses import ApiError
from app.modules.audit import service as audit
from app.modules.learning import drafts as d
from app.modules.learning import service as s
from app.modules.learning.models import CourseModule, Lesson, LessonDraft, ModuleDraft, Track
from app.modules.learning.schemas import ReviewItemOut, ReviewLessonOut, ReviewModuleOut, ReviewTrackOut
from app.modules.notifications.service import notify
from app.modules.users.models import User


async def _names(db: AsyncSession, ids: set[uuid.UUID | None]) -> dict[uuid.UUID, str]:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    rows = await db.execute(select(User.id, User.name).where(User.id.in_(ids)))
    return {uid: name for uid, name in rows.all()}


async def _branch_track(db: AsyncSession, director: User, track_id: uuid.UUID) -> Track:
    """Только курс своего филиала, чужой — «нет такого» (404)."""
    return await s.get_track(db, track_id, branch_id=director.branch_id)


# ---------- Что ждёт проверки ----------
async def queue(db: AsyncSession, director: User) -> list[ReviewTrackOut]:
    tracks = await s.list_tracks(db, only_active=False, branch_id=director.branch_id)
    result = []
    for track in tracks:
        pending = list(
            (
                await db.execute(
                    select(LessonDraft).where(LessonDraft.track_id == track.id, LessonDraft.status == "pending")
                )
            ).scalars()
        )
        new_modules = list(
            (
                await db.execute(
                    select(ModuleDraft)
                    .where(ModuleDraft.track_id == track.id, ModuleDraft.status == "pending")
                    .order_by(ModuleDraft.created_at)
                )
            ).scalars()
        )
        if not pending and not new_modules:
            continue
        names = await _names(db, {x.author_id for x in [*pending, *new_modules]})
        lesson_module = {}
        edit_ids = [x.lesson_id for x in pending if x.lesson_id]
        if edit_ids:
            rows = await db.execute(select(Lesson.id, Lesson.module_id).where(Lesson.id.in_(edit_ids)))
            lesson_module = dict(rows.all())

        def item(x: LessonDraft) -> ReviewItemOut:
            return ReviewItemOut(
                id=x.id, kind="edit" if x.lesson_id else "new", title=x.title,
                author_name=names.get(x.author_id, "—"), lesson_id=x.lesson_id,
            )

        modules = []
        for m in await s.list_modules(db, track.id):
            items = [item(x) for x in pending if x.module_id == m.id or lesson_module.get(x.lesson_id) == m.id]
            if items:
                modules.append(ReviewModuleOut(id=m.id, kind="module", title=m.title, order=m.position, items=items))
        last = len(await s.list_modules(db, track.id))
        for i, dm in enumerate(new_modules, start=last + 1):
            modules.append(ReviewModuleOut(
                id=dm.id, kind="draft", title=dm.title, order=i, author_name=names.get(dm.author_id, "—"),
                items=[item(x) for x in dm.lessons if x.status == "pending"],
            ))
        result.append(ReviewTrackOut(id=track.id, title=track.title, modules=modules))
    return result


async def lesson(db: AsyncSession, director: User, draft_id: uuid.UUID) -> ReviewLessonOut:
    draft = await db.get(LessonDraft, draft_id)
    if draft is None:
        raise s.not_found("Урок")
    await _branch_track(db, director, draft.track_id)
    if draft.lesson_id:
        real = await s.get_lesson(db, draft.lesson_id)
        return ReviewLessonOut(draft=await d.lesson_for_mentor(db, real), current=await s.lesson_out(db, real))
    return ReviewLessonOut(draft=await d.draft_out(db, draft))


# ---------- Принято / Вернуть ----------
async def _module_items(db: AsyncSession, director: User, module_id: uuid.UUID):
    """(трек, настоящий модуль | None, черновик модуля | None, черновики уроков на проверке)."""
    module = await db.get(CourseModule, module_id)
    if module is not None:
        track = await _branch_track(db, director, module.track_id)
        lesson_ids = [x.id for x in module.lessons]
        conds = LessonDraft.module_id == module.id
        if lesson_ids:
            conds = conds | LessonDraft.lesson_id.in_(lesson_ids)
        items = list((await db.execute(select(LessonDraft).where(conds, LessonDraft.status == "pending"))).scalars())
        return track, module, None, items
    draft_module = await db.get(ModuleDraft, module_id)
    if draft_module is None:
        raise s.not_found("Модуль")
    track = await _branch_track(db, director, draft_module.track_id)
    items = [x for x in draft_module.lessons if x.status == "pending"]
    if draft_module.status != "pending" and not items:
        raise ApiError(422, "VALIDATION_ERROR", "В этом модуле нечего проверять")
    return track, None, draft_module, items


def _copy(lesson: Lesson, draft: LessonDraft) -> None:
    lesson.title = draft.title
    lesson.duration_minutes = draft.duration_minutes
    lesson.theory_content = draft.theory_content
    lesson.video_url = draft.video_url
    lesson.example_code = draft.example_code or {}
    lesson.exercise = draft.exercise
    lesson.quiz = draft.quiz or []


async def _next_position(db: AsyncSession, model, column, value) -> int:
    last = await db.scalar(select(func.max(model.position)).where(column == value))
    return (last or 0) + 1


async def approve(db: AsyncSession, director: User, module_id: uuid.UUID) -> int:
    track, module, draft_module, items = await _module_items(db, director, module_id)
    if module is not None and not items:
        raise ApiError(422, "VALIDATION_ERROR", "В этом модуле нечего проверять")
    authors = {x.author_id for x in items}
    if draft_module is not None:
        # новый модуль ментора становится настоящим — в конце курса
        authors.add(draft_module.author_id)
        module = CourseModule(
            track_id=track.id, title=draft_module.title, description=draft_module.description,
            position=await _next_position(db, CourseModule, CourseModule.track_id, track.id),
        )
        db.add(module)
        await db.flush()
    count = 0
    for x in items:
        if x.lesson_id:
            _copy(await s.get_lesson(db, x.lesson_id), x)
        else:
            lesson = Lesson(
                module_id=module.id, title=x.title, xp_reward=50,
                position=await _next_position(db, Lesson, Lesson.module_id, module.id),
            )
            _copy(lesson, x)
            db.add(lesson)
            await db.flush()
        await db.delete(x)
        count += 1
    await db.flush()
    if draft_module is not None:
        # уроки модуля, которые ментор ещё не отправил, остаются черновиками — уже в новом модуле.
        # Переносим запросом: иначе каскад удалил бы их вместе с черновиком модуля.
        await db.execute(
            update(LessonDraft)
            .where(LessonDraft.draft_module_id == draft_module.id)
            .values(module_id=module.id, draft_module_id=None)
        )
        db.expire(draft_module, ["lessons"])
        await db.delete(draft_module)
    notify(
        db, [a for a in authors if a], f"Принято: {module.title}",
        f"Директор принял уроки курса «{track.title}». Ученики уже видят их.",
        kind="success", link="/mentor/course",
    )
    audit.record(db, director, "Update", "Module", f"Принято: «{module.title}» ({track.title}), уроков: {count}",
                 branch=director.branch, entity_id=module.id)
    await db.commit()
    return count


async def return_back(db: AsyncSession, director: User, module_id: uuid.UUID, comment: str) -> int:
    track, module, draft_module, items = await _module_items(db, director, module_id)
    if module is not None and not items:
        raise ApiError(422, "VALIDATION_ERROR", "В этом модуле нечего проверять")
    authors = {x.author_id for x in items}
    for x in items:
        x.status, x.comment = "returned", comment.strip()
    title = module.title if module else draft_module.title
    if draft_module is not None:
        authors.add(draft_module.author_id)
        draft_module.status, draft_module.comment = "returned", comment.strip()
    notify(
        db, [a for a in authors if a], f"Вернули на доработку: {title}",
        comment.strip(), kind="warning", link="/mentor/course",
    )
    audit.record(db, director, "Update", "Module", f"Возвращено на доработку: «{title}» ({track.title})",
                 branch=director.branch, entity_id=module_id)
    await db.commit()
    return len(items)
