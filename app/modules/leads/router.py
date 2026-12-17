"""/leads — заявки отдела продаж."""

import uuid

from fastapi import APIRouter, Query, status

from app.core.deps import DB, CurrentUser
from app.core.responses import PageMeta, Envelope, ok
from app.modules.leads import service as s
from app.modules.leads.schemas import LeadCreateIn, LeadNoteIn, LeadOut, LeadStats, LeadUpdateIn

router = APIRouter(prefix="/leads", tags=["лиды"])


@router.get("/stats", response_model=Envelope[LeadStats])
async def stats(user: CurrentUser, db: DB):
    return ok(await s.stats(db, user))


@router.get("", response_model=Envelope[list[LeadOut]])
async def leads(
    user: CurrentUser,
    db: DB,
    status: str | None = Query(None, pattern="^(all|active|new|contacted|trial|won|lost)$"),
    search: str | None = Query(None, max_length=100),
    page: int = Query(1, ge=1),
    page_size: int = Query(s.PAGE_SIZE, ge=1, le=100, alias="pageSize"),
):
    """Лиды по страницам (по 50): фильтр и поиск делает база."""
    rows, total = await s.page(db, user, status, search, page, page_size)
    return ok([await s.lead_out(db, x) for x in rows], PageMeta(page=page, page_size=page_size, total=total))


@router.post("", response_model=Envelope[LeadOut], status_code=status.HTTP_201_CREATED)
async def create(data: LeadCreateIn, user: CurrentUser, db: DB):
    return ok(await s.lead_out(db, await s.create(db, user, data)))


@router.patch("/{lead_id}", response_model=Envelope[LeadOut])
async def update(lead_id: uuid.UUID, data: LeadUpdateIn, user: CurrentUser, db: DB):
    return ok(await s.lead_out(db, await s.update(db, user, lead_id, data)))


@router.post("/{lead_id}/notes", response_model=Envelope[LeadOut])
async def note(lead_id: uuid.UUID, data: LeadNoteIn, user: CurrentUser, db: DB):
    return ok(await s.lead_out(db, await s.add_note(db, user, lead_id, data.text, data.kind)))
