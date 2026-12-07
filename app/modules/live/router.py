"""Онлайн-уроки.

/mentor/live-sessions, /mentor/course-lessons — ментор назначает урок своей группе
/live-sessions/me — ученик: расписание и записи своей группы
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, status

from app.core.deps import DB, CurrentUser, require_role
from app.core.responses import Envelope, ok
from app.modules.groups import service as groups
from app.modules.live import service as live
from app.modules.live.schemas import CourseLessonOut, LiveSessionIn, LiveSessionOut, LiveSessionPatch
from app.modules.users.models import User

Mentor = Annotated[User, Depends(require_role("mentor"))]

mentor_router = APIRouter(prefix="/mentor", tags=["mentor: онлайн-уроки"])


@mentor_router.get("/course-lessons", response_model=Envelope[list[CourseLessonOut]])
async def course_lessons(mentor: Mentor, db: DB):
    """Уроки курсов, которые идут в группах ментора — для выбора при назначении."""
    track_ids = {g.track_id for g in await groups.list_mentor_groups(db, mentor)}
    return ok(await live.course_lessons(db, track_ids))


@mentor_router.get("/live-sessions", response_model=Envelope[list[LiveSessionOut]])
async def sessions(mentor: Mentor, db: DB):
    return ok(await live.sessions_out(db, await live.mentor_sessions(db, mentor)))


@mentor_router.post("/live-sessions", response_model=Envelope[LiveSessionOut], status_code=status.HTTP_201_CREATED)
async def create(data: LiveSessionIn, mentor: Mentor, db: DB):
    [out] = await live.sessions_out(db, [await live.create(db, mentor, data)])
    return ok(out)


@mentor_router.patch("/live-sessions/{session_id}", response_model=Envelope[LiveSessionOut])
async def update(session_id: uuid.UUID, data: LiveSessionPatch, mentor: Mentor, db: DB):
    session = await live.get_own(db, mentor, session_id)
    [out] = await live.sessions_out(db, [await live.update(db, mentor, session, data)])
    return ok(out)


@mentor_router.delete("/live-sessions/{session_id}", response_model=Envelope[None])
async def delete(session_id: uuid.UUID, mentor: Mentor, db: DB):
    session = await live.get_own(db, mentor, session_id)
    await db.delete(session)
    await db.commit()
    return ok(None)


student_router = APIRouter(tags=["обучение"])


@student_router.get("/live-sessions/me", response_model=Envelope[list[LiveSessionOut]])
async def my_sessions(user: CurrentUser, db: DB):
    if user.group_id is None:
        return ok([])
    return ok(await live.sessions_out(db, await live.group_sessions(db, user.group_id)))
