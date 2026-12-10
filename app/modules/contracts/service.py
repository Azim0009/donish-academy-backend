"""Договоры: шаблоны и выдача договора новому сотруднику."""

import uuid
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.responses import ApiError
from app.modules.branches.models import Branch
from app.modules.contracts.models import Contract, ContractTemplate
from app.modules.contracts.templates import CONTRACT_ROLES, DEFAULT_TEMPLATES, fill, person_data
from app.modules.users.models import User


async def template_for(db: AsyncSession, role: str) -> ContractTemplate:
    tpl = await db.scalar(select(ContractTemplate).where(ContractTemplate.role == role))
    if tpl is None:
        title, body = DEFAULT_TEMPLATES[role]
        tpl = ContractTemplate(role=role, title=title, body=body)
        db.add(tpl)
        await db.flush()
    return tpl


async def make_contract(db: AsyncSession, user: User) -> Contract | None:
    """Договор с данными человека. Без commit — сохранится вместе с созданием аккаунта."""
    if user.role not in CONTRACT_ROLES:
        return None
    existing = await db.scalar(select(Contract).where(Contract.user_id == user.id))
    if existing:
        return existing
    tpl = await template_for(db, user.role)
    branch = await db.get(Branch, user.branch_id) if user.branch_id else None
    data = person_data(
        name=user.name, first_name=user.first_name, last_name=user.last_name, role=user.role,
        phone=user.phone, login=user.email, branch_name=branch.name if branch else None,
        branch_address=branch.address if branch else None,
        created=user.created_at.date() if user.created_at else date.today(),
    )
    contract = Contract(
        user_id=user.id, user_name=user.name, role=user.role, branch_id=user.branch_id,
        branch_name=branch.name if branch else None, title=tpl.title, body=fill(tpl.body, data),
    )
    db.add(contract)
    return contract


async def templates(db: AsyncSession, roles: tuple[str, ...]) -> list[ContractTemplate]:
    return [await template_for(db, r) for r in roles]


async def update_template(db: AsyncSession, me: User, template_id: uuid.UUID, title: str, body: str,
                          allowed: tuple[str, ...]) -> ContractTemplate:
    tpl = await db.get(ContractTemplate, template_id)
    if tpl is None:
        raise ApiError(404, "ENTITY_NOT_FOUND", "Шаблон не найден")
    if tpl.role not in allowed:
        raise ApiError(403, "FORBIDDEN", "Шаблон договора директора меняет только SuperAdmin")
    tpl.title, tpl.body, tpl.updated_by = title.strip(), body.strip(), me.name
    await db.commit()
    await db.refresh(tpl)
    return tpl


async def contracts(db: AsyncSession, *, branch_id: uuid.UUID | None, roles: tuple[str, ...],
                    role: str | None, search: str | None) -> list[Contract]:
    query = select(Contract).where(Contract.role.in_(roles)).order_by(Contract.created_at.desc())
    if branch_id is not None:
        query = query.where(Contract.branch_id == branch_id)
    if role and role != "all":
        query = query.where(Contract.role == role)
    rows = list((await db.execute(query)).scalars())
    if search:
        q = search.strip().lower()
        rows = [c for c in rows if q in f"{c.user_name} {c.branch_name or ''}".lower()]
    return rows
