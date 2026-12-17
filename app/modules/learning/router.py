"""Обучение.

/director/...   — директор наполняет курсы: модули, уроки, редактор урока
/tracks, /lessons — ученик (и все вошедшие) смотрит включённые курсы
/mentor/lessons  — ментор наполняет уроки курса своей группы
/superadmin/tracks — SuperAdmin включает и выключает курсы
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy import func, select

from app.core.deps import DB, CurrentUser, require_role
from app.core.responses import ApiError, Envelope, ok
from app.modules.groups import service as groups
from app.modules.learning import progress as pr
from app.modules.live import service as live
from app.modules.learning import drafts, review
from app.modules.learning import service as s
from app.modules.assessment.models import Submission
from app.modules.learning.schemas import (
    BuilderTrackOut,
    ReturnIn,
    ReviewLessonOut,
    ReviewTrackOut,
    SubmitOut,
    BranchStudents,
    CodeFiles,
    CompleteOut,
    LessonCreateIn,
    LessonOut,
    LessonSummary,
    LessonUpdateIn,
    ModuleCreateIn,
    ModuleOut,
    ModuleWithTrackOut,
    MySubmissionOut,
    NetworkTrackOut,
    ProgressOut,
    QuizAnswersIn,
    QuizResultOut,
    ReorderIn,
    TrackActiveIn,
    TrackCreateIn,
    TrackModulesOut,
    TrackOut,
)
from app.modules.users.models import User
from app.modules.branches.models import Branch
from app.modules.groups.models import Group

Director = Annotated[User, Depends(require_role("director"))]
Mentor = Annotated[User, Depends(require_role("mentor"))]
SuperAdmin = Annotated[User, Depends(require_role("super_admin"))]

# ---------- Директор ----------
director_router = APIRouter(prefix="/director", tags=["director: курсы"])


@director_router.get("/tracks", response_model=Envelope[list[TrackOut]])
async def director_tracks(director: Director, db: DB):
    """Только курсы своего филиала."""
    return ok(await s.tracks_out(db, await s.list_tracks(db, only_active=False, branch_id=director.branch_id)))


@director_router.post("/tracks", response_model=Envelope[TrackOut], status_code=status.HTTP_201_CREATED)
async def director_create_track(data: TrackCreateIn, director: Director, db: DB):
    return ok(await s.track_out(db, await s.create_track(db, director, data)))


@director_router.delete("/tracks/{track_id}", response_model=Envelope[None])
async def director_delete_track(track_id: uuid.UUID, director: Director, db: DB):
    """Только курс своего филиала, без групп и без прогресса учеников."""
    await s.delete_track(db, director, await s.get_track(db, track_id, branch_id=director.branch_id))
    return ok(None)


@director_router.get("/tracks/{track_id}/modules", response_model=Envelope[TrackModulesOut])
async def director_modules(track_id: uuid.UUID, director: Director, db: DB):
    track = await s.get_track(db, track_id, branch_id=director.branch_id)
    modules = await s.list_modules(db, track.id)
    return ok(
        TrackModulesOut(track=await s.track_out(db, track), modules=[s.module_out(m) for m in modules])
    )


@director_router.post(
    "/tracks/{track_id}/modules", response_model=Envelope[ModuleOut], status_code=status.HTTP_201_CREATED
)
async def director_create_module(track_id: uuid.UUID, data: ModuleCreateIn, director: Director, db: DB):
    await s.get_track(db, track_id, branch_id=director.branch_id)
    return ok(s.module_out(await s.create_module(db, director, track_id, data)))


@director_router.put("/tracks/{track_id}/modules", response_model=Envelope[None])
async def director_reorder(track_id: uuid.UUID, data: ReorderIn, director: Director, db: DB):
    await s.get_track(db, track_id, branch_id=director.branch_id)
    await s.reorder_modules(db, track_id, data.order)
    return ok(None)


@director_router.get("/modules/{module_id}/lessons", response_model=Envelope[ModuleWithTrackOut])
async def director_module(module_id: uuid.UUID, director: Director, db: DB):
    module = await s.get_module_in_branch(db, module_id, director.branch_id)
    track = await s.get_track(db, module.track_id)
    return ok(ModuleWithTrackOut(module=s.module_out(module), track=await s.track_out(db, track)))


@director_router.post(
    "/modules/{module_id}/lessons",
    response_model=Envelope[LessonSummary],
    status_code=status.HTTP_201_CREATED,
)
async def director_create_lesson(module_id: uuid.UUID, data: LessonCreateIn, director: Director, db: DB):
    await s.get_module_in_branch(db, module_id, director.branch_id)
    return ok(s.lesson_summary(await s.create_lesson(db, director, module_id, data)))


@director_router.get("/lessons/{lesson_id}", response_model=Envelope[LessonOut])
async def director_lesson(lesson_id: uuid.UUID, director: Director, db: DB):
    return ok(await s.lesson_out(db, await s.get_lesson_in_branch(db, lesson_id, director.branch_id)))


@director_router.put("/lessons/{lesson_id}", response_model=Envelope[LessonOut])
async def director_save_lesson(lesson_id: uuid.UUID, data: LessonUpdateIn, director: Director, db: DB):
    await s.get_lesson_in_branch(db, lesson_id, director.branch_id)
    lesson = await s.update_lesson(db, director, lesson_id, data)
    return ok(await s.lesson_out(db, lesson))


# ---------- Директор: проверка уроков ментора (этап D) ----------
@director_router.get("/review", response_model=Envelope[list[ReviewTrackOut]])
async def director_review(director: Director, db: DB):
    """Что прислали менторы: по курсам и модулям (месяцам)."""
    return ok(await review.queue(db, director))


@director_router.get("/review/lessons/{draft_id}", response_model=Envelope[ReviewLessonOut])
async def director_review_lesson(draft_id: uuid.UUID, director: Director, db: DB):
    """Урок на проверке + что сейчас видят ученики (если это правка)."""
    return ok(await review.lesson(db, director, draft_id))


@director_router.post("/review/modules/{module_id}/approve", response_model=Envelope[SubmitOut])
async def director_approve(module_id: uuid.UUID, director: Director, db: DB):
    """«Принято»: всё из модуля уходит ученикам."""
    return ok(SubmitOut(sent=await review.approve(db, director, module_id)))


@director_router.post("/review/modules/{module_id}/return", response_model=Envelope[SubmitOut])
async def director_return(module_id: uuid.UUID, data: ReturnIn, director: Director, db: DB):
    """«Вернуть»: ментор видит комментарий, исправляет и отправляет снова."""
    return ok(SubmitOut(sent=await review.return_back(db, director, module_id, data.comment)))


# ---------- Ученик (любой вошедший): только включённые курсы своего филиала ----------
# у SuperAdmin филиала нет (None) — он видит курсы всех филиалов
student_router = APIRouter(tags=["обучение"])


# «ничей» филиал: такого филиала нет — фильтр по нему отдаёт пустой список и 404
NO_BRANCH = uuid.UUID(int=0)


def course_branch(user: User) -> uuid.UUID | None:
    """Курсы какого филиала видит человек.

    None (все филиалы) — только SuperAdmin. Партнёр курсы компании не видит никогда,
    даже если прикреплён к филиалу. Остальные — только свой филиал; нет филиала — ничего.
    Нельзя, чтобы «нет филиала» значило «все филиалы».
    """
    if user.role == "super_admin":
        return None
    if user.role == "partner" or user.branch_id is None:
        return NO_BRANCH
    return user.branch_id


async def modules_with_progress(db, user: User, track) -> tuple[list[ModuleOut], list]:
    """Модули курса со статусами этого ученика (пройден / идёт / закрыт)."""
    db_modules = await s.list_modules(db, track.id)
    outs = [s.module_out(m) for m in db_modules]
    lesson_ids = [lesson.id for m in db_modules for lesson in m.lessons]
    pr.apply_progress(outs, db_modules, await pr.progress_map(db, user, lesson_ids))
    return outs, db_modules


async def track_with_progress(db, user: User, track) -> TrackOut:
    out = await s.track_out(db, track)
    outs, _ = await modules_with_progress(db, user, track)
    out.progress = pr.track_progress(outs)
    return out


@student_router.get("/tracks", response_model=Envelope[list[TrackOut]])
async def tracks(user: CurrentUser, db: DB):
    return ok([await track_with_progress(db, user, t) for t in await s.list_tracks(db, only_active=True, branch_id=course_branch(user))])


@student_router.get("/tracks/{track_id}", response_model=Envelope[TrackOut])
async def track(track_id: uuid.UUID, user: CurrentUser, db: DB):
    return ok(await track_with_progress(db, user, await s.get_track(db, track_id, only_active=True, branch_id=course_branch(user))))


@student_router.get("/tracks/{track_id}/modules", response_model=Envelope[list[ModuleOut]])
async def modules(track_id: uuid.UUID, user: CurrentUser, db: DB):
    track = await s.get_track(db, track_id, only_active=True, branch_id=course_branch(user))
    outs, _ = await modules_with_progress(db, user, track)
    return ok(outs)


async def open_lesson(db, user: User, lesson_id: uuid.UUID):
    """Урок включённого курса и не из закрытого модуля."""
    lesson = await s.get_lesson(db, lesson_id)
    module = await s.get_module(db, lesson.module_id)
    # курс выключен или чужого филиала — урока «нет»
    await s.get_track(db, module.track_id, only_active=True, branch_id=course_branch(user))
    await pr.ensure_unlocked(db, user, lesson)
    return lesson


@student_router.get("/lessons/{lesson_id}", response_model=Envelope[LessonOut])
async def lesson(lesson_id: uuid.UUID, user: CurrentUser, db: DB):
    lesson = await open_lesson(db, user, lesson_id)
    out = await s.lesson_out(db, lesson)
    pr.lesson_status(out, (await pr.progress_map(db, user, [lesson.id])).get(lesson.id))
    # онлайн-урок группы ученика по этому уроку и его запись
    session = await live.for_lesson(db, user, lesson.id)
    if session:
        out.live_session = session.model_dump(mode="json", by_alias=True)
        out.recording_url = session.recording_url or ""
    # последняя отправка домашки: статус, комментарий ментора и код
    last = await db.scalar(
        select(Submission)
        .where(Submission.user_id == user.id, Submission.lesson_id == lesson.id)
        .order_by(Submission.created_at.desc())
        .limit(1)
    )
    if last:
        out.my_submission = MySubmissionOut(
            status=last.status, feedback=last.feedback, attempt=last.attempt, code=CodeFiles(**(last.code or {}))
        )
    # ни готовое решение, ни правильные ответы теста ученику заранее не отдаём
    if out.exercise:
        out.exercise.solution_code = None
    for q in out.quiz:
        q.correct_answer_index = None
    return ok(out)


@student_router.post("/lessons/{lesson_id}/quiz", response_model=Envelope[QuizResultOut])
async def check_quiz(lesson_id: uuid.UUID, data: QuizAnswersIn, user: CurrentUser, db: DB):
    lesson = await open_lesson(db, user, lesson_id)
    result = s.check_quiz(lesson, data.answers)
    await pr.save_quiz(db, user, lesson, result)
    return ok(result)


@student_router.post("/progress/lesson/{lesson_id}/complete", response_model=Envelope[CompleteOut])
async def complete(lesson_id: uuid.UUID, user: CurrentUser, db: DB):
    lesson = await open_lesson(db, user, lesson_id)
    return ok(CompleteOut(xp_earned=await pr.complete_lesson(db, user, lesson)))


@student_router.get("/progress/me", response_model=Envelope[ProgressOut])
async def my_progress(user: CurrentUser, db: DB):
    track = await pr.my_track(db, user)
    outs, db_modules = await modules_with_progress(db, user, track) if track else ([], [])
    return ok(await pr.my_progress(db, user, track, outs, db_modules))


# ---------- Ментор: уроки курса своей группы ----------
mentor_router = APIRouter(prefix="/mentor", tags=["mentor: уроки"])


async def mentor_lesson(db, mentor: User, lesson_id: uuid.UUID):
    """Урок курса, который идёт в одной из групп ментора. Чужой курс — 403."""
    lesson = await s.get_lesson(db, lesson_id)
    module = await s.get_module(db, lesson.module_id)
    if module.track_id not in {g.track_id for g in await groups.list_mentor_groups(db, mentor)}:
        raise ApiError(403, "FORBIDDEN", "Этот курс не идёт в ваших группах")
    return lesson


@mentor_router.get("/lessons/{lesson_id}", response_model=Envelope[LessonOut])
async def mentor_get_lesson(lesson_id: uuid.UUID, mentor: Mentor, db: DB):
    """Урок курса группы; если ментор его правит — с правками (они ждут проверки)."""
    return ok(await drafts.lesson_for_mentor(db, await mentor_lesson(db, mentor, lesson_id)))


@mentor_router.put("/lessons/{lesson_id}", response_model=Envelope[LessonOut])
async def mentor_save_lesson(lesson_id: uuid.UUID, data: LessonUpdateIn, mentor: Mentor, db: DB):
    """Правка ментора уходит в черновик: ученики видят старую версию, пока директор не примет."""
    lesson = await mentor_lesson(db, mentor, lesson_id)
    return ok(await drafts.save_lesson_edit(db, mentor, lesson, data))


# ---------- Ментор: конструктор курса — новые модули и уроки (этап C) ----------
@mentor_router.get("/course-builder", response_model=Envelope[list[BuilderTrackOut]])
async def mentor_builder(mentor: Mentor, db: DB):
    """Курсы групп ментора: принятые модули и уроки + его черновики и правки."""
    return ok(await drafts.builder(db, mentor))


@mentor_router.post("/tracks/{track_id}/modules", response_model=Envelope[None], status_code=status.HTTP_201_CREATED)
async def mentor_add_module(track_id: uuid.UUID, data: ModuleCreateIn, mentor: Mentor, db: DB):
    await drafts.add_module(db, mentor, track_id, data)
    return ok(None)


@mentor_router.post("/modules/{module_id}/lessons", response_model=Envelope[LessonOut], status_code=status.HTTP_201_CREATED)
async def mentor_add_lesson(module_id: uuid.UUID, data: LessonCreateIn, mentor: Mentor, db: DB):
    """module_id — принятый модуль или черновик модуля."""
    return ok(await drafts.draft_out(db, await drafts.add_lesson(db, mentor, module_id, data)))


@mentor_router.get("/draft-lessons/{draft_id}", response_model=Envelope[LessonOut])
async def mentor_get_draft(draft_id: uuid.UUID, mentor: Mentor, db: DB):
    return ok(await drafts.draft_out(db, await drafts.get_draft(db, mentor, draft_id)))


@mentor_router.put("/draft-lessons/{draft_id}", response_model=Envelope[LessonOut])
async def mentor_save_draft(draft_id: uuid.UUID, data: LessonUpdateIn, mentor: Mentor, db: DB):
    return ok(await drafts.save_draft(db, mentor, await drafts.get_draft(db, mentor, draft_id), data))


@mentor_router.delete("/draft-lessons/{draft_id}", response_model=Envelope[None])
async def mentor_delete_draft(draft_id: uuid.UUID, mentor: Mentor, db: DB):
    """Удалить новый урок-черновик или отменить правку урока (id принятого урока)."""
    await drafts.delete_draft_lesson(db, mentor, draft_id)
    return ok(None)


@mentor_router.delete("/draft-modules/{module_id}", response_model=Envelope[None])
async def mentor_delete_draft_module(module_id: uuid.UUID, mentor: Mentor, db: DB):
    await drafts.delete_draft_module(db, mentor, module_id)
    return ok(None)


@mentor_router.post("/tracks/{track_id}/submit", response_model=Envelope[SubmitOut])
async def mentor_submit(track_id: uuid.UUID, mentor: Mentor, db: DB):
    """Отправить директору всё новое и изменённое по курсу."""
    return ok(SubmitOut(sent=await drafts.submit(db, mentor, track_id)))


# ---------- SuperAdmin ----------
super_router = APIRouter(prefix="/superadmin", tags=["superadmin: курсы"])


@super_router.get("/tracks", response_model=Envelope[list[NetworkTrackOut]])
async def super_tracks(_: SuperAdmin, db: DB):
    db_tracks = await s.list_tracks(db, only_active=False, branch_id=None)
    tracks = await s.tracks_out(db, db_tracks)
    # у каждого курса один филиал — показываем его и сколько учеников в группах курса
    branches = {b.id: b for b in (await db.execute(select(Branch))).scalars()}
    students = dict(
        (
            await db.execute(
                select(Group.track_id, func.count(User.id))
                .join(User, User.group_id == Group.id)
                .where(User.role == "student")
                .group_by(Group.track_id)
            )
        ).all()
    )
    out = []
    for t, row in zip(tracks, db_tracks, strict=True):
        b = branches.get(row.branch_id)
        out.append(
            NetworkTrackOut(
                **t.model_dump(),
                branches=[BranchStudents(id=b.id, name=b.name, students=students.get(row.id, 0))] if b else [],
            )
        )
    return ok(out)


@super_router.patch("/tracks/{track_id}", response_model=Envelope[TrackOut])
async def super_toggle(track_id: uuid.UUID, data: TrackActiveIn, admin: SuperAdmin, db: DB):
    return ok(await s.track_out(db, await s.set_active(db, admin, track_id, data.is_active)))
