"""/tasks — задачи сотрудникам (любой сотрудник видит свои; ставят директор, администратор, SuperAdmin)."""

import uuid

from fastapi import APIRouter, Query, status

from app.core.deps import DB, CurrentUser
from app.core.responses import ApiError, Envelope, ok
from app.modules.tasks import service as t
from app.modules.tasks.schemas import CommentIn, TaskAssignee, TaskCreateIn, TaskList, TaskOut, TaskUpdateIn

router = APIRouter(prefix="/tasks", tags=["задачи"])


def staff_only(user) -> None:
    if user.role == "student":
        raise ApiError(403, "FORBIDDEN", "Задачи — только для сотрудников")


@router.get("", response_model=Envelope[TaskList])
async def tasks(
    user: CurrentUser,
    db: DB,
    scope: str = Query("mine", pattern="^(mine|created|all)$"),
    search: str | None = Query(None, max_length=100),
):
    staff_only(user)
    rows = await t.list_tasks(db, user, scope, search)
    return ok(TaskList(tasks=[await t.task_out(db, x) for x in rows], me=t.assignee_out(user)))


@router.get("/assignees", response_model=Envelope[list[TaskAssignee]])
async def assignees(user: CurrentUser, db: DB):
    staff_only(user)
    return ok([t.assignee_out(u) for u in await t.assignees(db, user)])


@router.post("", response_model=Envelope[TaskOut], status_code=status.HTTP_201_CREATED)
async def create(data: TaskCreateIn, user: CurrentUser, db: DB):
    staff_only(user)
    return ok(await t.task_out(db, await t.create(db, user, data)))


@router.patch("/{task_id}", response_model=Envelope[TaskOut])
async def update(task_id: uuid.UUID, data: TaskUpdateIn, user: CurrentUser, db: DB):
    staff_only(user)
    return ok(await t.task_out(db, await t.update(db, user, task_id, data)))


@router.delete("/{task_id}", response_model=Envelope[None])
async def delete(task_id: uuid.UUID, user: CurrentUser, db: DB):
    staff_only(user)
    await t.delete(db, user, task_id)
    return ok(None)


@router.post("/{task_id}/comments", response_model=Envelope[TaskOut])
async def comment(task_id: uuid.UUID, data: CommentIn, user: CurrentUser, db: DB):
    staff_only(user)
    return ok(await t.task_out(db, await t.comment(db, user, task_id, data.text)))
