"""Правила лидов."""

import uuid
from datetime import datetime, timedelta

from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.search import like_pattern
from app.core.responses import ApiError
from app.modules.branches.models import Branch
from app.modules.leads.models import LEAD_SOURCES, LEAD_STATUSES, STATUS_RU, Lead, LeadNote
from app.modules.leads.schemas import LeadCreateIn, LeadNoteOut, LeadOut, LeadStats, LeadUpdateIn
from app.modules.notifications.service import link_for, notify
from app.modules.users.models import User

# кто работает с лидами: продажи, администратор и директор — своего филиала, SuperAdmin — все
CAN_SEE = {"sales", "administrator", "director", "super_admin"}


def last9(phone: str) -> str:
    return "".join(ch for ch in phone if ch.isdigit())[-9:]


def ensure_access(me: User) -> None:
    if not CAN_SEE & set(me.all_roles):
        raise ApiError(403, "FORBIDDEN", "Нет доступа к лидам")


def _scope(query, me: User):
    return query if me.role == "super_admin" else query.where(Lead.branch_id == me.branch_id)


async def lead_out(db: AsyncSession, lead: Lead) -> LeadOut:
    branch = await db.get(Branch, lead.branch_id)
    assigned = await db.get(User, lead.assigned_to_id) if lead.assigned_to_id else None
    return LeadOut(
        id=lead.id, name=lead.name, phone=lead.phone, source=lead.source, course=lead.course,
        status=lead.status, trial_at=lead.trial_at, lost_reason=lead.lost_reason,
        assigned_to_id=lead.assigned_to_id, assigned_to_name=assigned.name if assigned else None,
        branch_id=lead.branch_id, branch_name=branch.name if branch else "",
        student_id=lead.student_id,
        notes=[LeadNoteOut.model_validate(n) for n in lead.notes],
        created_at=lead.created_at, updated_at=lead.updated_at,
    )


async def get(db: AsyncSession, me: User, lead_id: uuid.UUID) -> Lead:
    ensure_access(me)
    lead = await db.get(Lead, lead_id, populate_existing=True)
    if lead is None or (me.role != "super_admin" and lead.branch_id != me.branch_id):
        raise ApiError(404, "ENTITY_NOT_FOUND", "Лид не найден")
    return lead


def _today_range() -> tuple[datetime, datetime]:
    now = datetime.now().astimezone()
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    return start, start + timedelta(days=1)


ACTIVE = ("new", "contacted", "trial")
PAGE_SIZE = 50


def _filtered(me: User, status: str | None, search: str | None):
    """Фильтр и поиск — в базе (раньше грузили все лиды и фильтровали в Python)."""
    query = _scope(select(Lead), me)
    if status == "active":
        query = query.where(Lead.status.in_(ACTIVE))
    elif status and status != "all":
        query = query.where(Lead.status == status)
    if search and search.strip():
        q = like_pattern(search)
        query = query.where(or_(Lead.name.ilike(q), Lead.phone.ilike(q), Lead.course.ilike(q)))
    return query


async def page(
    db: AsyncSession, me: User, status: str | None, search: str | None, page_no: int, page_size: int
) -> tuple[list[Lead], int]:
    """Одна страница лидов: пробные на сегодня — наверх, потом свежие."""
    ensure_access(me)
    query = _filtered(me, status, search)
    total = await db.scalar(select(func.count()).select_from(query.subquery()))
    start, end = _today_range()
    trial_today = case((and_(Lead.status == "trial", Lead.trial_at >= start, Lead.trial_at < end), 0), else_=1)
    rows = await db.execute(
        query.order_by(trial_today, Lead.updated_at.desc()).limit(page_size).offset((page_no - 1) * page_size)
    )
    return list(rows.scalars()), total or 0


async def stats(db: AsyncSession, me: User) -> LeadStats:
    """Счётчики считает база (GROUP BY), а не Python по всем лидам."""
    ensure_access(me)
    base = _scope(select(Lead), me).subquery()
    by_status = dict.fromkeys(LEAD_STATUSES, 0)
    for st, n in (await db.execute(select(base.c.status, func.count()).group_by(base.c.status))).all():
        by_status[st] = n
    by_source = dict.fromkeys(LEAD_SOURCES, 0)
    for src, n in (await db.execute(select(base.c.source, func.count()).group_by(base.c.source))).all():
        by_source[src] = n
    total = sum(by_status.values())
    start, end = _today_range()
    new_today = await db.scalar(
        select(func.count()).select_from(base).where(base.c.created_at >= start, base.c.created_at < end)
    )
    trials_today = await db.scalar(
        select(func.count()).select_from(base)
        .where(base.c.status == "trial", base.c.trial_at >= start, base.c.trial_at < end)
    )
    return LeadStats(
        by_status=by_status,
        by_source=by_source,
        conversion=round(by_status["won"] / total * 100) if total else 0,
        new_today=new_today or 0,
        trials_today=trials_today or 0,
    )


async def create(db: AsyncSession, me: User, data: LeadCreateIn) -> Lead:
    ensure_access(me)
    if me.role == "super_admin" or me.branch_id is None:
        raise ApiError(403, "FORBIDDEN", "Лида добавляет филиал")
    digits = func.right(func.regexp_replace(Lead.phone, r"\D", "", "g"), 9)
    twin = await db.scalar(
        _scope(select(Lead.id), me).where(digits == last9(data.phone), Lead.status != "lost").limit(1)
    )
    if twin is not None:
        raise ApiError(409, "CONFLICT", "Лид с этим телефоном уже есть")
    sales = "sales" in me.all_roles
    lead = Lead(
        branch_id=me.branch_id, name=data.name.strip(), phone=data.phone.strip(), source=data.source,
        course=data.course.strip() or "Fullstack + AI", status="new",
        assigned_to_id=me.id if sales else None,
        notes=[LeadNote(author_name=me.name, kind="note", text=data.comment.strip())] if data.comment.strip() else [],
    )
    db.add(lead)
    await db.commit()
    return await db.get(Lead, lead.id, populate_existing=True)


async def update(db: AsyncSession, me: User, lead_id: uuid.UUID, data: LeadUpdateIn) -> Lead:
    lead = await get(db, me, lead_id)
    fields = data.model_fields_set
    trial_at = data.trial_at if "trial_at" in fields else lead.trial_at
    if data.status == "trial" and not trial_at:
        raise ApiError(422, "VALIDATION_ERROR", "Укажите время пробного урока")
    if data.status == "lost" and not (data.lost_reason or "").strip():
        raise ApiError(422, "VALIDATION_ERROR", "Укажите причину отказа")
    prev = lead.status
    for f in ("name", "phone", "course", "source", "status"):
        if f in fields and getattr(data, f) is not None:
            setattr(lead, f, getattr(data, f))
    if "trial_at" in fields:
        lead.trial_at = data.trial_at
    if data.status == "lost":
        lead.lost_reason = data.lost_reason.strip()
    elif data.status:
        lead.lost_reason = None
    if "sales" in me.all_roles and (data.take_me or (data.status and lead.assigned_to_id is None)):
        lead.assigned_to_id = me.id
    if data.status and data.status != prev:
        extra = ""
        if data.status == "trial" and lead.trial_at:
            extra = f" ({lead.trial_at.astimezone().strftime('%d.%m %H:%M')})"
        elif data.status == "lost":
            extra = f": {lead.lost_reason}"
        lead.notes.append(LeadNote(author_name=me.name, kind="status",
                                   text=f"{STATUS_RU[prev]} → {STATUS_RU[data.status]}{extra}"))
        if data.status == "won":
            # записался — администратору: создать ученику аккаунт и взять оплату
            admins = (
                await db.execute(
                    select(User.id).where(User.branch_id == lead.branch_id, User.role == "administrator",
                                          User.is_blocked.is_(False))
                )
            ).scalars()
            notify(db, list(admins), "Новый ученик от отдела продаж",
                   f"{lead.name}, {lead.phone} — создайте аккаунт и примите оплату.",
                   kind="success", link=link_for("administrator", "students"))
    await db.commit()
    return await db.get(Lead, lead.id, populate_existing=True)


async def add_note(db: AsyncSession, me: User, lead_id: uuid.UUID, text: str, kind: str) -> Lead:
    lead = await get(db, me, lead_id)
    lead.notes.append(LeadNote(author_name=me.name, kind=kind, text=text.strip()))
    lead.updated_at = datetime.now().astimezone()
    await db.commit()
    return await db.get(Lead, lead.id, populate_existing=True)


async def won_without_account(db: AsyncSession, branch_id: uuid.UUID) -> list[Lead]:
    rows = await db.execute(
        select(Lead)
        .where(Lead.branch_id == branch_id, Lead.status == "won", Lead.student_id.is_(None))
        .order_by(Lead.updated_at.desc())
    )
    return list(rows.scalars())
