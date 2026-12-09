"""Создание и чтение уведомлений.

notify() только добавляет запись в сессию — она сохранится вместе с действием,
которое её вызвало (одним commit). Push на телефон добавим поверх этой функции.
"""

import uuid

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.notifications.models import Notification

# старые уведомления не нужны: в колокольчике последние 50
LIMIT = 50


def link_for(role: str, page: str) -> str:
    """Ссылка на раздел панели роли: link_for("mentor", "tasks") → /mentor/tasks."""
    return f"/{'super-admin' if role == 'super_admin' else role}/{page}"


def notify(
    db: AsyncSession, user_ids: list[uuid.UUID] | uuid.UUID, title: str, body: str = "",
    *, kind: str = "info", link: str | None = None,
) -> None:
    for uid in user_ids if isinstance(user_ids, list) else [user_ids]:
        db.add(Notification(user_id=uid, title=title[:200], body=body[:1000], kind=kind, link=link, is_read=False))


async def my_list(db: AsyncSession, user_id: uuid.UUID) -> list[Notification]:
    rows = await db.execute(
        select(Notification)
        .where(Notification.user_id == user_id)
        .order_by(Notification.created_at.desc())
        .limit(LIMIT)
    )
    return list(rows.scalars())


async def mark_read(db: AsyncSession, user_id: uuid.UUID, notification_id: uuid.UUID | None) -> None:
    """Одно (по id) или все уведомления пользователя — прочитаны. Чужие не трогаем."""
    query = update(Notification).where(Notification.user_id == user_id, Notification.is_read.is_(False))
    if notification_id is not None:
        query = query.where(Notification.id == notification_id)
    await db.execute(query.values(is_read=True))
    await db.commit()
