"""Журнал аудита — раздел SuperAdmin."""

from fastapi import APIRouter, Depends, Query

from app.core.deps import DB, require_role
from app.core.responses import Envelope, ok
from app.modules.audit import service
from app.modules.audit.schemas import AuditLogOut

router = APIRouter(
    prefix="/superadmin",
    tags=["superadmin: журнал аудита"],
    dependencies=[Depends(require_role("super_admin"))],
)


@router.get("/audit-logs", response_model=Envelope[list[AuditLogOut]])
async def audit_logs(
    db: DB,
    search: str | None = Query(None, max_length=100),
    action: str | None = None,
):
    logs = await service.list_logs(db, search=search, action=action)
    return ok([AuditLogOut.model_validate(log) for log in logs])
