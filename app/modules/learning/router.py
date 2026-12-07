"""Обучение.

/director/...   — директор наполняет курсы: модули, уроки, редактор урока
/tracks, /lessons — ученик (и все вошедшие) смотрит включённые курсы
/superadmin/tracks — SuperAdmin включает и выключает курсы
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, status

from app.core.deps import DB, CurrentUser, require_role
from app.core.responses import Envelope, ok
from app.modules.learning import service as s
from app.modules.learning.schemas import (
    LessonCreateIn,
    LessonOut,
    LessonSummary,
    LessonUpdateIn,
    ModuleCreateIn,
    ModuleOut,
    ModuleWithTrackOut,
    NetworkTrackOut,
    QuizAnswersIn,
    QuizResultOut,
    ReorderIn,
    TrackActiveIn,
    TrackCreateIn,
    TrackModulesOut,
    TrackOut,
)
from app.modules.users.models import User

Director = Annotated[User, Depends(require_role("director"))]
SuperAdmin = Annotated[User, Depends(require_role("super_admin"))]

# ---------- Директор ----------
director_router = APIRouter(prefix="/director", tags=["director: курсы"])


@director_router.get("/tracks", response_model=Envelope[list[TrackOut]])
async def director_tracks(_: Director, db: DB):
    return ok(await s.tracks_out(db, await s.list_tracks(db, only_active=False)))


@director_router.post("/tracks", response_model=Envelope[TrackOut], status_code=status.HTTP_201_CREATED)
async def director_create_track(data: TrackCreateIn, director: Director, db: DB):
    return ok(await s.track_out(db, await s.create_track(db, director, data)))


@director_router.get("/tracks/{track_id}/modules", response_model=Envelope[TrackModulesOut])
async def director_modules(track_id: uuid.UUID, _: Director, db: DB):
    track = await s.get_track(db, track_id)
    modules = await s.list_modules(db, track.id)
    return ok(
        TrackModulesOut(track=await s.track_out(db, track), modules=[s.module_out(m) for m in modules])
    )


@director_router.post(
    "/tracks/{track_id}/modules", response_model=Envelope[ModuleOut], status_code=status.HTTP_201_CREATED
)
async def director_create_module(track_id: uuid.UUID, data: ModuleCreateIn, director: Director, db: DB):
    return ok(s.module_out(await s.create_module(db, director, track_id, data)))


@director_router.put("/tracks/{track_id}/modules", response_model=Envelope[None])
async def director_reorder(track_id: uuid.UUID, data: ReorderIn, _: Director, db: DB):
    await s.reorder_modules(db, track_id, data.order)
    return ok(None)


@director_router.get("/modules/{module_id}/lessons", response_model=Envelope[ModuleWithTrackOut])
async def director_module(module_id: uuid.UUID, _: Director, db: DB):
    module = await s.get_module(db, module_id)
    track = await s.get_track(db, module.track_id)
    return ok(ModuleWithTrackOut(module=s.module_out(module), track=await s.track_out(db, track)))


@director_router.post(
    "/modules/{module_id}/lessons",
    response_model=Envelope[LessonSummary],
    status_code=status.HTTP_201_CREATED,
)
async def director_create_lesson(module_id: uuid.UUID, data: LessonCreateIn, director: Director, db: DB):
    return ok(s.lesson_summary(await s.create_lesson(db, director, module_id, data)))


@director_router.get("/lessons/{lesson_id}", response_model=Envelope[LessonOut])
async def director_lesson(lesson_id: uuid.UUID, _: Director, db: DB):
    return ok(await s.lesson_out(db, await s.get_lesson(db, lesson_id)))


@director_router.put("/lessons/{lesson_id}", response_model=Envelope[LessonOut])
async def director_save_lesson(lesson_id: uuid.UUID, data: LessonUpdateIn, director: Director, db: DB):
    lesson = await s.update_lesson(db, director, lesson_id, data)
    return ok(await s.lesson_out(db, lesson))


# ---------- Ученик (любой вошедший): только включённые курсы ----------
student_router = APIRouter(tags=["обучение"])


@student_router.get("/tracks", response_model=Envelope[list[TrackOut]])
async def tracks(_: CurrentUser, db: DB):
    return ok(await s.tracks_out(db, await s.list_tracks(db, only_active=True)))


@student_router.get("/tracks/{track_id}", response_model=Envelope[TrackOut])
async def track(track_id: uuid.UUID, _: CurrentUser, db: DB):
    return ok(await s.track_out(db, await s.get_track(db, track_id, only_active=True)))


@student_router.get("/tracks/{track_id}/modules", response_model=Envelope[list[ModuleOut]])
async def modules(track_id: uuid.UUID, _: CurrentUser, db: DB):
    track = await s.get_track(db, track_id, only_active=True)
    return ok([s.module_out(m) for m in await s.list_modules(db, track.id)])


@student_router.get("/lessons/{lesson_id}", response_model=Envelope[LessonOut])
async def lesson(lesson_id: uuid.UUID, _: CurrentUser, db: DB):
    lesson = await s.get_lesson(db, lesson_id)
    module = await s.get_module(db, lesson.module_id)
    await s.get_track(db, module.track_id, only_active=True)  # курс выключен — урока «нет»
    out = await s.lesson_out(db, lesson)
    # ни готовое решение, ни правильные ответы теста ученику заранее не отдаём
    if out.exercise:
        out.exercise.solution_code = None
    for q in out.quiz:
        q.correct_answer_index = None
    return ok(out)


@student_router.post("/lessons/{lesson_id}/quiz", response_model=Envelope[QuizResultOut])
async def check_quiz(lesson_id: uuid.UUID, data: QuizAnswersIn, _: CurrentUser, db: DB):
    lesson = await s.get_lesson(db, lesson_id)
    module = await s.get_module(db, lesson.module_id)
    await s.get_track(db, module.track_id, only_active=True)
    return ok(s.check_quiz(lesson, data.answers))


# ---------- SuperAdmin ----------
super_router = APIRouter(prefix="/superadmin", tags=["superadmin: курсы"])


@super_router.get("/tracks", response_model=Envelope[list[NetworkTrackOut]])
async def super_tracks(_: SuperAdmin, db: DB):
    tracks = await s.tracks_out(db, await s.list_tracks(db, only_active=False))
    # в каких филиалах идёт курс — появится вместе с группами (задача 4.4)
    return ok([NetworkTrackOut(**t.model_dump()) for t in tracks])


@super_router.patch("/tracks/{track_id}", response_model=Envelope[TrackOut])
async def super_toggle(track_id: uuid.UUID, data: TrackActiveIn, admin: SuperAdmin, db: DB):
    return ok(await s.track_out(db, await s.set_active(db, admin, track_id, data.is_active)))
