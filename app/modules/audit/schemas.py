"""Запись журнала для фронтенда (AuditLog в models.ts)."""

import uuid
from datetime import datetime

from pydantic import Field

from app.core.responses import CamelModel


class AuditLogOut(CamelModel):
    id: uuid.UUID
    user_name: str = Field(validation_alias="actor_name")
    user_role: str = Field(validation_alias="actor_role")
    branch_name: str | None
    action: str
    entity_type: str
    description: str
    ip_address: str
    created_at: datetime
