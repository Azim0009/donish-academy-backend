"""Запросы директоров.

/superadmin/requests — SuperAdmin: список и решение (одобрить / отклонить)
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.core.deps import DB, require_role
from app.core.responses import Envelope, ok
from app.modules.requests import service as r
from app.modules.requests.schemas import CrossRequestOut, RequestStatusIn
from app.modules.users.models import User

SuperAdmin = Annotated[User, Depends(require_role("super_admin"))]

super_router = APIRouter(prefix="/superadmin/requests", tags=["superadmin: запросы"])


@super_router.get("", response_model=Envelope[list[CrossRequestOut]])
async def requests(
    _: SuperAdmin,
    db: DB,
    status: str | None = Query(None, max_length=10),
    search: str | None = Query(None, max_length=100),
):
    return ok([CrossRequestOut.model_validate(x) for x in await r.list_requests(db, status, search)])


@super_router.patch("/{request_id}/status", response_model=Envelope[CrossRequestOut])
async def set_status(request_id: uuid.UUID, data: RequestStatusIn, admin: SuperAdmin, db: DB):
    return ok(CrossRequestOut.model_validate(await r.decide(db, admin, request_id, data.status)))
