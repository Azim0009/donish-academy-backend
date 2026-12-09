"""/notifications — колокольчик любого вошедшего пользователя."""

import uuid
from datetime import datetime

from fastapi import APIRouter

from app.core.deps import DB, CurrentUser
from app.core.responses import CamelModel, Envelope, ok
from app.modules.notifications import service as n

router = APIRouter(prefix="/notifications", tags=["уведомления"])


class NotificationOut(CamelModel):
    id: uuid.UUID
    title: str
    body: str
    is_read: bool
    kind: str
    link: str | None
    created_at: datetime


@router.get("", response_model=Envelope[list[NotificationOut]])
async def notifications(user: CurrentUser, db: DB):
    return ok([NotificationOut.model_validate(x) for x in await n.my_list(db, user.id)])


@router.patch("/{notification_id}/read", response_model=Envelope[None])
async def read(notification_id: uuid.UUID, user: CurrentUser, db: DB):
    await n.mark_read(db, user.id, notification_id)
    return ok(None)


@router.post("/read-all", response_model=Envelope[None])
async def read_all(user: CurrentUser, db: DB):
    await n.mark_read(db, user.id, None)
    return ok(None)
