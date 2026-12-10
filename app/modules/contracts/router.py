"""Договоры и настройки платформы.

/director/contract-templates, /director/contracts   — директор: шаблоны админа и ментора, договоры филиала
/superadmin/contract-templates, /superadmin/contracts — SuperAdmin: все шаблоны и договоры
/superadmin/settings                                 — настройки платформы
"""

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import EmailStr, Field, field_validator
from sqlalchemy import select

from app.core.deps import DB, require_role
from app.core.responses import CamelModel, Envelope, ok
from app.modules.audit import service as audit
from app.modules.contracts import service as s
from app.modules.contracts.templates import CONTRACT_ROLES
from app.modules.settings.models import DEFAULTS, PlatformSettings
from app.modules.users.models import User
from app.modules.users.schemas import check_no_html

Director = Annotated[User, Depends(require_role("director"))]
SuperAdmin = Annotated[User, Depends(require_role("super_admin"))]
DIRECTOR_ROLES = ("administrator", "mentor")

director_router = APIRouter(prefix="/director", tags=["director: договоры"])
super_router = APIRouter(prefix="/superadmin", tags=["superadmin: договоры и настройки"])


class TemplateOut(CamelModel):
    id: uuid.UUID
    role: str
    title: str
    body: str
    updated_at: datetime
    updated_by: str


class TemplateIn(CamelModel):
    title: str = Field(min_length=3, max_length=200)
    body: str = Field(min_length=20, max_length=50_000)

    no_html = field_validator("title", "body")(check_no_html)


class ContractOut(CamelModel):
    id: uuid.UUID
    user_id: uuid.UUID
    user_name: str
    role: str
    branch_id: uuid.UUID | None
    branch_name: str | None
    title: str
    body: str
    created_at: datetime


class SettingsIn(CamelModel):
    platform_name: str = Field(min_length=2, max_length=80)
    default_language: str = Field(pattern="^(ru|tg|en)$")
    registration_open: bool
    email_verification: bool
    maintenance_mode: bool
    password_min_length: int = Field(ge=6, le=64)
    session_days: int = Field(ge=1, le=90)
    support_email: EmailStr

    no_html = field_validator("platform_name")(check_no_html)


# ---------- Директор ----------
@director_router.get("/contract-templates", response_model=Envelope[list[TemplateOut]])
async def director_templates(_: Director, db: DB):
    rows = await s.templates(db, DIRECTOR_ROLES)
    await db.commit()
    return ok([TemplateOut.model_validate(t) for t in rows])


@director_router.put("/contract-templates/{template_id}", response_model=Envelope[TemplateOut])
async def director_update_template(template_id: uuid.UUID, data: TemplateIn, me: Director, db: DB):
    return ok(TemplateOut.model_validate(await s.update_template(db, me, template_id, data.title, data.body, DIRECTOR_ROLES)))


@director_router.get("/contracts", response_model=Envelope[list[ContractOut]])
async def director_contracts(me: Director, db: DB, search: str | None = Query(None, max_length=100)):
    rows = await s.contracts(db, branch_id=me.branch_id, roles=DIRECTOR_ROLES, role=None, search=search)
    return ok([ContractOut.model_validate(c) for c in rows])


# ---------- SuperAdmin ----------
@super_router.get("/contract-templates", response_model=Envelope[list[TemplateOut]])
async def super_templates(_: SuperAdmin, db: DB):
    rows = await s.templates(db, CONTRACT_ROLES)
    await db.commit()
    return ok([TemplateOut.model_validate(t) for t in rows])


@super_router.put("/contract-templates/{template_id}", response_model=Envelope[TemplateOut])
async def super_update_template(template_id: uuid.UUID, data: TemplateIn, me: SuperAdmin, db: DB):
    return ok(TemplateOut.model_validate(await s.update_template(db, me, template_id, data.title, data.body, CONTRACT_ROLES)))


@super_router.get("/contracts", response_model=Envelope[list[ContractOut]])
async def super_contracts(
    _: SuperAdmin, db: DB,
    role: str | None = Query(None, max_length=20),
    search: str | None = Query(None, max_length=100),
):
    rows = await s.contracts(db, branch_id=None, roles=CONTRACT_ROLES, role=role, search=search)
    return ok([ContractOut.model_validate(c) for c in rows])


async def _settings_row(db) -> PlatformSettings:
    row = await db.scalar(select(PlatformSettings).limit(1))
    if row is None:
        row = PlatformSettings(data=dict(DEFAULTS))
        db.add(row)
        await db.flush()
    return row


@super_router.get("/settings", response_model=Envelope[dict])
async def settings_get(_: SuperAdmin, db: DB):
    row = await _settings_row(db)
    await db.commit()
    return ok({**DEFAULTS, **row.data})


@super_router.put("/settings", response_model=Envelope[dict])
async def settings_put(data: SettingsIn, me: SuperAdmin, db: DB):
    row = await _settings_row(db)
    row.data = data.model_dump(by_alias=True, mode="json")
    audit.record(db, me, "Update", "Settings", "Изменены настройки платформы")
    await db.commit()
    return ok({**DEFAULTS, **row.data})
