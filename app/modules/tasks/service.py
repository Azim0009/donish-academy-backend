"""Правила задач."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.responses import ApiError
from app.modules.branches.models import Branch
from app.modules.notifications.service import link_for, notify
from app.modules.tasks.models import ASSIGNEE_STATUSES, TASK_ASSIGN, Task, TaskComment
from app.modules.tasks.schemas import TaskAssignee, TaskCommentOut, TaskCreateIn, TaskOut, TaskUpdateIn
from app.modules.users.models import User


def assignee_out(u: User) -> TaskAssignee:
    return TaskAssignee(id=u.id, name=u.name, role=u.role, branch_name=u.branch.name if u.branch else None)


def is_manager(me: User, t: Task, assignee: User) -> bool:
    """Поставил задачу, SuperAdmin или директор филиала (кроме задач самому директору)."""
    return (
        t.created_by_id == me.id
        or me.role == "super_admin"
        or (me.role == "director" and t.branch_id == me.branch_id and assignee.role != "director")
    )


async def task_out(db: AsyncSession, t: Task) -> TaskOut:
    return (await tasks_out(db, [t]))[0]


async def tasks_out(db: AsyncSession, rows: list[Task]) -> list[TaskOut]:
    """Список задач: люди и филиалы — двумя запросами на весь список, а не по 3 на каждую задачу."""
    user_ids = {x.assignee_id for x in rows} | {x.created_by_id for x in rows}
    branch_ids = {x.branch_id for x in rows if x.branch_id}
    users = {u.id: u for u in (await db.execute(select(User).where(User.id.in_(user_ids)))).scalars()} if user_ids else {}
    branches = (
        {b.id: b for b in (await db.execute(select(Branch).where(Branch.id.in_(branch_ids)))).scalars()}
        if branch_ids else {}
    )
    return [_task_out(t, users[t.assignee_id], users[t.created_by_id], branches.get(t.branch_id)) for t in rows]


def _task_out(t: Task, assignee: User, creator: User, branch: Branch | None) -> TaskOut:
    return TaskOut(
        id=t.id, title=t.title, description=t.description, status=t.status, priority=t.priority,
        due_date=t.due_date,
        assignee_id=t.assignee_id, assignee_name=assignee.name, assignee_role=assignee.role,
        branch_id=t.branch_id, branch_name=branch.name if branch else None,
        created_by_id=t.created_by_id, created_by_name=creator.name, created_by_role=creator.role,
        created_at=t.created_at, updated_at=t.updated_at,
        comments=[TaskCommentOut.model_validate(c) for c in t.comments],
    )


async def assignees(db: AsyncSession, me: User) -> list[User]:
    roles = TASK_ASSIGN.get(me.role, ())
    if not roles:
        return []
    query = select(User).where(User.role.in_(roles), User.is_blocked.is_(False)).order_by(User.name)
    if me.role != "super_admin":
        query = query.where(User.branch_id == me.branch_id)
    return list((await db.execute(query)).scalars())


async def list_tasks(db: AsyncSession, me: User, scope: str, search: str | None) -> list[Task]:
    query = select(Task).order_by(Task.updated_at.desc())
    if scope == "created":
        query = query.where(Task.created_by_id == me.id)
    elif scope == "all":
        if me.role == "super_admin":
            pass
        elif me.role == "director":
            # всё своего филиала, кроме задач директору от SuperAdmin — их видит только сам директор
            query = query.where(or_(Task.branch_id == me.branch_id, Task.created_by_id == me.id, Task.assignee_id == me.id))
        else:
            query = query.where(or_(Task.created_by_id == me.id, Task.assignee_id == me.id))
    else:
        query = query.where(Task.assignee_id == me.id)
    tasks = list((await db.execute(query)).scalars())
    if search:
        s = search.strip().lower()
        outs = []
        for t in tasks:
            a = await db.get(User, t.assignee_id)
            c = await db.get(User, t.created_by_id)
            if s in f"{t.title} {a.name} {c.name}".lower():
                outs.append(t)
        tasks = outs
    return tasks


async def reload(db: AsyncSession, task_id: uuid.UUID) -> Task:
    """Свежая задача из базы вместе с комментариями."""
    return await db.get(Task, task_id, populate_existing=True)


async def get_visible(db: AsyncSession, me: User, task_id: uuid.UUID) -> tuple[Task, User, bool]:
    """Задача, исполнитель и «я руководитель». Чужая задача — 404."""
    t = await db.get(Task, task_id)
    if t is None:
        raise ApiError(404, "ENTITY_NOT_FOUND", "Задача не найдена")
    assignee = await db.get(User, t.assignee_id)
    manager = is_manager(me, t, assignee)
    if not manager and t.assignee_id != me.id:
        raise ApiError(404, "ENTITY_NOT_FOUND", "Задача не найдена")
    return t, assignee, manager


async def create(db: AsyncSession, me: User, data: TaskCreateIn) -> Task:
    to = await db.get(User, data.assignee_id)
    if (
        to is None
        or to.is_blocked
        or to.role not in TASK_ASSIGN.get(me.role, ())
        or (me.role != "super_admin" and to.branch_id != me.branch_id)
    ):
        raise ApiError(403, "FORBIDDEN", "Этому сотруднику вы не можете ставить задачи")
    t = Task(
        title=data.title.strip(), description=data.description.strip(), status="todo",
        priority=data.priority, due_date=data.due_date,
        assignee_id=to.id, created_by_id=me.id, branch_id=to.branch_id, comments=[],
    )
    db.add(t)
    await db.flush()  # нужен id задачи для ссылки в уведомлении
    notify(db, to.id, "Новая задача", f"{me.name}: {t.title}", link=_task_link(to.role, "mine", t.id))
    await db.commit()
    return await reload(db, t.id)


async def update(db: AsyncSession, me: User, task_id: uuid.UUID, data: TaskUpdateIn) -> Task:
    t, assignee, manager = await get_visible(db, me, task_id)
    fields = data.model_fields_set
    if not manager:
        # исполнитель меняет только статус и только до «На проверке»
        if fields - {"status"}:
            raise ApiError(403, "FORBIDDEN", "Менять задачу может только тот, кто её поставил")
        if data.status and data.status not in ASSIGNEE_STATUSES:
            raise ApiError(403, "FORBIDDEN", "Закрывает задачу тот, кто её поставил")
    prev = t.status
    for f in ("title", "description", "status", "priority"):
        if f in fields and getattr(data, f) is not None:
            setattr(t, f, getattr(data, f).strip() if f in ("title", "description") else getattr(data, f))
    if "due_date" in fields:
        t.due_date = data.due_date
    creator = await db.get(User, t.created_by_id)
    if t.status == "review" and prev != "review":
        notify(db, creator.id, "Задача выполнена — проверьте", f"{assignee.name}: {t.title}",
               link=_task_link(creator.role, "created", t.id))
    if t.status == "done" and prev != "done" and me.id != assignee.id:
        notify(db, assignee.id, "Задача принята", t.title, kind="success", link=_task_link(assignee.role, "mine", t.id))
    await db.commit()
    return await reload(db, t.id)


def _task_link(role: str, scope: str, task_id: uuid.UUID) -> str:
    """Ссылка из уведомления: сразу нужная вкладка («Мне» / «Я поставил») и открытая задача."""
    return f"{link_for(role, 'tasks')}?scope={scope}&task={task_id}"


async def delete(db: AsyncSession, me: User, task_id: uuid.UUID) -> None:
    t, _, manager = await get_visible(db, me, task_id)
    if not manager:
        raise ApiError(403, "FORBIDDEN", "Удалить может только тот, кто поставил")
    await db.delete(t)
    await db.commit()


async def comment(db: AsyncSession, me: User, task_id: uuid.UUID, text: str) -> Task:
    t, assignee, _ = await get_visible(db, me, task_id)
    t.comments.append(TaskComment(task_id=t.id, author_name=me.name, text=text.strip()))
    creator = await db.get(User, t.created_by_id)
    other = creator if assignee.id == me.id else assignee
    notify(db, other.id, f"Комментарий к задаче: {t.title}", f"{me.name}: {text.strip()}",
           link=_task_link(other.role, "created" if other.id == creator.id else "mine", t.id))
    t.updated_at = datetime.now(UTC)  # задача поднимается вверх списка
    await db.commit()
    return await reload(db, t.id)
