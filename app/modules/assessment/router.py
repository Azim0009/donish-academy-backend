"""Этап 5: работы и баллы.

/exercises/{id}/submit   — ученик отправляет решение задания урока (id задания = id урока)
/mentor/submissions      — очередь ментора: работы учеников его групп, проверка
/mentor/groups/{id}/scores, /mentor/scores, /mentor/extra-exam — журнал баллов
/progress/scores         — ученик видит свои баллы
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.core.deps import DB, CurrentUser, require_role
from app.core.responses import ApiError, Envelope, ok
from app.modules.assessment import service as a
from app.modules.assessment.schemas import (
    ExtraExamIn,
    GroupScoresOut,
    MyScoresOut,
    ReviewIn,
    SubmissionOut,
    SubmitIn,
    SubmitOut,
    WeekScoreIn,
    WeekScoreOut,
)
from app.modules.groups import service as g
from app.modules.learning.router import open_lesson
from app.modules.users.models import User

Mentor = Annotated[User, Depends(require_role("mentor"))]

student_router = APIRouter(tags=["задания и баллы"])
mentor_router = APIRouter(prefix="/mentor", tags=["mentor: проверка и баллы"])


async def mentor_group_ids(db, mentor: User) -> list[uuid.UUID]:
    return [x.id for x in await g.list_mentor_groups(db, mentor)]


async def student_of_mentor(db, mentor: User, student_id: uuid.UUID):
    """Ученик одной из групп ментора и его группа."""
    student = await db.get(User, student_id)
    if student is None or student.role != "student" or student.group_id is None:
        raise ApiError(404, "ENTITY_NOT_FOUND", "Ученик не найден")
    return student, await g.get_for_mentor(db, mentor, student.group_id)


# ---------- Ученик ----------
@student_router.post(
    "/exercises/{exercise_id}/submit", response_model=Envelope[SubmitOut], status_code=status.HTTP_201_CREATED
)
async def submit(exercise_id: uuid.UUID, data: SubmitIn, user: CurrentUser, db: DB):
    lesson = await open_lesson(db, user, exercise_id)  # чужой курс или закрытый модуль — нельзя
    sub = await a.submit(db, user, lesson, data.code.model_dump())
    return ok(SubmitOut(id=sub.id, status=sub.status, submitted_at=sub.created_at))


@student_router.get("/progress/scores", response_model=Envelope[MyScoresOut])
async def my_scores(user: CurrentUser, db: DB):
    if user.group_id is None:
        raise ApiError(404, "ENTITY_NOT_FOUND", "Группа не найдена")
    group = await g.get_group(db, user.group_id)
    out = await g.group_out(db, group)
    current_month, current_week, months = await a.my_scores(db, user, group)
    return ok(
        MyScoresOut(
            group_name=group.name, mentor_name=out.mentor_name,
            current_month=current_month, current_week=current_week, months=months,
        )
    )


# ---------- Ментор: проверка работ ----------
@mentor_router.get("/submissions", response_model=Envelope[list[SubmissionOut]])
async def submissions(
    mentor: Mentor,
    db: DB,
    status: str | None = Query(None, pattern="^(all|pending|passed|failed)$"),
    search: str | None = Query(None, max_length=100),
):
    subs = await a.mentor_submissions(db, await mentor_group_ids(db, mentor), status, search)
    return ok(await a.submissions_out(db, subs))


@mentor_router.get("/submissions/{submission_id}", response_model=Envelope[SubmissionOut])
async def submission(submission_id: uuid.UUID, mentor: Mentor, db: DB):
    sub = await a.get_for_mentor(db, await mentor_group_ids(db, mentor), submission_id)
    return ok((await a.submissions_out(db, [sub]))[0])


@mentor_router.post("/submissions/{submission_id}/review", response_model=Envelope[SubmissionOut])
async def review(submission_id: uuid.UUID, data: ReviewIn, mentor: Mentor, db: DB):
    sub = await a.get_for_mentor(db, await mentor_group_ids(db, mentor), submission_id)
    sub = await a.review(db, mentor, sub, data.status, data.feedback)
    return ok((await a.submissions_out(db, [sub]))[0])


# ---------- Ментор: журнал баллов ----------
@mentor_router.get("/groups/{group_id}/scores", response_model=Envelope[GroupScoresOut])
async def group_scores(group_id: uuid.UUID, mentor: Mentor, db: DB, month: int | None = Query(None, ge=1, le=3)):
    group = await g.get_for_mentor(db, mentor, group_id)
    return ok(await a.group_scores(db, group, month))


@mentor_router.put("/scores", response_model=Envelope[WeekScoreOut])
async def save_week(data: WeekScoreIn, mentor: Mentor, db: DB):
    _, group = await student_of_mentor(db, mentor, data.student_id)
    return ok(a.week_out(await a.save_week(db, mentor, group, data)))


@mentor_router.put("/extra-exam", response_model=Envelope[ExtraExamIn])
async def extra_exam(data: ExtraExamIn, mentor: Mentor, db: DB):
    student, _ = await student_of_mentor(db, mentor, data.student_id)
    await a.set_extra(db, mentor, student, data.month, data.passed)
    return ok(data)
