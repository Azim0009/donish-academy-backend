"""Правила запросов: директор просит, SuperAdmin решает."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.search import like_pattern
from app.core.responses import ApiError
from app.modules.audit import service as audit
from app.modules.groups.models import Group
from app.modules.requests.models import CrossRequest
from app.modules.notifications.service import link_for, notify
from app.modules.users.models import User


async def pending_group_deletes(db: AsyncSession, group_ids: list[uuid.UUID]) -> set[uuid.UUID]:
    """Каким группам из списка уже отправлен запрос на удаление."""
    if not group_ids:
        return set()
    rows = await db.scalars(
        select(CrossRequest.entity_id).where(
            CrossRequest.type == "groupDelete",
            CrossRequest.status == "new",
            CrossRequest.entity_id.in_(group_ids),
        )
    )
    return set(rows)


async def students_count(db: AsyncSession, group: Group) -> int:
    return await db.scalar(
        select(func.count()).where(User.group_id == group.id, User.role == "student")
    )


async def request_group_delete(db: AsyncSession, director: User, group: Group, comment: str) -> CrossRequest:
    if await students_count(db, group):
        raise ApiError(409, "CONFLICT", "В группе есть ученики. Удалить можно только пустую группу")
    if group.id in await pending_group_deletes(db, [group.id]):
        raise ApiError(409, "CONFLICT", "Запрос на удаление этой группы уже отправлен")
    req = CrossRequest(
        type="groupDelete",
        status="new",
        branch_id=director.branch_id,
        from_branch=director.branch.name if director.branch else "—",
        to_branch=None,
        subject=f"Группа {group.name}",
        comment=comment,
        created_by_id=director.id,
        created_by=director.name,
        entity_id=group.id,
    )
    db.add(req)
    admins = (await db.execute(select(User.id).where(User.role == "super_admin", User.is_blocked.is_(False)))).scalars()
    notify(db, list(admins), "Запрос на удаление группы", f"{req.from_branch}: {director.name} — группа {group.name}",
           link=link_for("super_admin", "requests"))
    audit.record(
        db, director, "Create", "Request", f"Запрос на удаление группы {group.name}",
        branch=director.branch, entity_id=group.id,
    )
    await db.commit()
    await db.refresh(req)
    return req


async def list_requests(db: AsyncSession, status: str | None, search: str | None) -> list[CrossRequest]:
    query = select(CrossRequest).order_by(CrossRequest.created_at.desc())
    if status and status != "all":
        query = query.where(CrossRequest.status == status)
    if search:
        like = like_pattern(search)
        query = query.where(
            or_(
                CrossRequest.subject.ilike(like),
                CrossRequest.from_branch.ilike(like),
                CrossRequest.to_branch.ilike(like),
                CrossRequest.created_by.ilike(like),
            )
        )
    return list((await db.execute(query)).scalars())


async def decide(db: AsyncSession, admin: User, request_id: uuid.UUID, status: str) -> CrossRequest:
    req = await db.get(CrossRequest, request_id)
    if req is None:
        raise ApiError(404, "ENTITY_NOT_FOUND", "Запрос не найден")
    if req.status != "new":
        raise ApiError(409, "CONFLICT", "По этому запросу уже принято решение")

    if status == "approved" and req.type == "groupDelete":
        group = await db.get(Group, req.entity_id) if req.entity_id else None
        if group is not None:
            # пока ждали решения, в группу могли добавить учеников
            if await students_count(db, group):
                raise ApiError(409, "CONFLICT", "В группе уже есть ученики — отклоните запрос")
            await db.delete(group)  # онлайн-уроки группы удалятся вместе с ней
            audit.record(db, admin, "Delete", "Group", f"Удалена группа {group.name} ({req.from_branch})", entity_id=group.id)

    req.status = status
    req.decided_at = datetime.now(UTC)
    word = "Одобрен" if status == "approved" else "Отклонён"
    audit.record(db, admin, "Update", "Request", f"{word} запрос: {req.subject}", entity_id=req.id)
    if req.created_by_id:
        notify(db, req.created_by_id, f"Запрос {word.lower()}", req.subject,
               kind="success" if status == "approved" else "warning", link=link_for("director", "groups"))
    await db.commit()
    await db.refresh(req)
    return req
