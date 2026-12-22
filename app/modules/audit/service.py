"""Запись и чтение журнала аудита.

record() только добавляет запись в сессию — она сохраняется ВМЕСТЕ с самим
действием одним commit. Действие отменилось (ошибка) — записи тоже нет.
"""

import uuid

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.search import like_pattern
from app.core.request_context import client_ip
from app.modules.audit.models import AuditLog
from app.modules.branches.models import Branch
from app.modules.users.models import User

# сколько последних записей отдаём в списке
LIST_LIMIT = 500


def record(
    db: AsyncSession,
    actor: User,
    action: str,
    entity_type: str,
    description: str,
    *,
    branch: Branch | None = None,
    entity_id: uuid.UUID | None = None,
) -> None:
    db.add(
        AuditLog(
            actor_id=actor.id,
            actor_name=actor.name,
            actor_role=actor.role,
            branch_id=branch.id if branch else None,
            branch_name=branch.name if branch else None,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            description=description[:500],
            ip_address=client_ip.get(),
        )
    )


async def list_logs(
    db: AsyncSession,
    *,
    search: str | None = None,
    action: str | None = None,
    branch_id: uuid.UUID | None = None,
    limit: int = LIST_LIMIT,
) -> list[AuditLog]:
    query = select(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit)
    if action and action != "all":
        query = query.where(AuditLog.action == action)
    if branch_id:
        query = query.where(AuditLog.branch_id == branch_id)
    if search:
        like = like_pattern(search)
        query = query.where(
            or_(AuditLog.description.ilike(like), AuditLog.actor_name.ilike(like))
        )
    return list((await db.execute(query)).scalars())
