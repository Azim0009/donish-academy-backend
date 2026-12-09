"""Правила этапа 8 для бухгалтера: журнал расходов, отчёт директору, инвентаризация."""

import uuid
from collections import defaultdict
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.responses import ApiError
from app.modules.accounting.models import (
    STAFF_ROLES,
    AccountantReport,
    ExpenseEntry,
    InventoryCheck,
    InventoryItem,
)
from app.modules.accounting.schemas import (
    ExpenseIn,
    ExpenseOut,
    InventoryCheckOut,
    InventoryIn,
    InventoryOut,
    InventoryPatchIn,
    LastCheck,
)
from app.modules.audit import service as audit
from app.modules.branches.models import Branch
from app.modules.notifications.service import link_for, notify
from app.modules.payments.models import Payment
from app.modules.users.models import User

LOCKED = "Этот период уже в отчёте у директора — запись менять нельзя"


def today(branch: Branch) -> date:
    return datetime.now(ZoneInfo(branch.time_zone or "Asia/Dushanbe")).date()


# ---------- Приход из оплат ----------
async def period_income(db: AsyncSession, branch: Branch, date_from: date, date_to: date) -> tuple[int, int]:
    """Сумма и число оплат филиала, принятых с date_from по date_to (по местному времени филиала)."""
    tz = branch.time_zone or "Asia/Dushanbe"
    local_day = func.date(func.timezone(tz, Payment.created_at))
    row = (
        await db.execute(
            select(func.coalesce(func.sum(Payment.amount), 0), func.count(Payment.id)).where(
                Payment.branch_id == branch.id, local_day >= date_from, local_day <= date_to
            )
        )
    ).one()
    return int(row[0]), int(row[1])


# ---------- Журнал расходов ----------
async def _locked_periods(db: AsyncSession, branch_id: uuid.UUID) -> list[tuple[date, date]]:
    rows = await db.execute(
        select(AccountantReport.date_from, AccountantReport.date_to).where(
            AccountantReport.branch_id == branch_id, AccountantReport.status.in_(("sent", "accepted"))
        )
    )
    return [(a, b) for a, b in rows.all()]


def _is_locked(day: date, periods: list[tuple[date, date]]) -> bool:
    return any(a <= day <= b for a, b in periods)


def expense_out(e: ExpenseEntry, periods: list[tuple[date, date]]) -> ExpenseOut:
    return ExpenseOut(
        id=e.id, branch_id=e.branch_id, date=e.date, category=e.category, amount=e.amount,
        employee_id=e.employee_id, employee_name=e.employee_name, employee_role=e.employee_role,
        description=e.description, method=e.method, created_by=e.created_by, created_at=e.created_at,
        locked=_is_locked(e.date, periods),
    )


async def expenses(db: AsyncSession, branch: Branch) -> list[ExpenseOut]:
    rows = await db.execute(
        select(ExpenseEntry)
        .where(ExpenseEntry.branch_id == branch.id)
        .order_by(ExpenseEntry.date.desc(), ExpenseEntry.created_at.desc())
    )
    periods = await _locked_periods(db, branch.id)
    return [expense_out(e, periods) for e in rows.scalars()]


async def employees(db: AsyncSession, branch_id: uuid.UUID) -> list[User]:
    rows = await db.execute(
        select(User).where(User.branch_id == branch_id, User.role.in_(STAFF_ROLES), User.is_blocked.is_(False))
    )
    return sorted(rows.scalars(), key=lambda u: (STAFF_ROLES.index(u.role), u.name))


async def _check_expense(db: AsyncSession, branch: Branch, data: ExpenseIn) -> tuple[User | None, str]:
    if data.date > today(branch):
        raise ApiError(422, "VALIDATION_ERROR", "Дата не может быть в будущем")
    if _is_locked(data.date, await _locked_periods(db, branch.id)):
        raise ApiError(409, "CONFLICT", LOCKED)
    description = data.description.strip()
    emp = None
    if data.category == "salary":
        emp = await db.get(User, data.employee_id) if data.employee_id else None
        if emp is None or emp.branch_id != branch.id or emp.role not in STAFF_ROLES:
            raise ApiError(422, "VALIDATION_ERROR", "Выберите сотрудника")
    elif len(description) < 2:
        raise ApiError(422, "VALIDATION_ERROR", "Напишите, за что заплатили")
    return emp, description


def _apply(e: ExpenseEntry, data: ExpenseIn, emp: User | None, description: str) -> None:
    e.date, e.category, e.amount, e.method, e.description = (
        data.date, data.category, data.amount, data.method, description,
    )
    e.employee_id = emp.id if emp else None
    e.employee_name = emp.name if emp else None
    e.employee_role = emp.role if emp else None


async def add_expense(db: AsyncSession, me: User, branch: Branch, data: ExpenseIn) -> ExpenseOut:
    emp, description = await _check_expense(db, branch, data)
    e = ExpenseEntry(branch_id=branch.id, created_by=me.name)
    _apply(e, data, emp, description)
    db.add(e)
    audit.record(db, me, "Create", "Expense", f"Расход {data.amount} TJS ({data.category}) за {data.date}",
                 branch=branch)
    await db.commit()
    await db.refresh(e)
    return expense_out(e, [])


async def _own_entry(db: AsyncSession, branch: Branch, entry_id: uuid.UUID) -> ExpenseEntry:
    e = await db.get(ExpenseEntry, entry_id)
    if e is None or e.branch_id != branch.id:
        raise ApiError(404, "ENTITY_NOT_FOUND", "Запись не найдена")
    if _is_locked(e.date, await _locked_periods(db, branch.id)):
        raise ApiError(409, "CONFLICT", LOCKED)
    return e


async def update_expense(db: AsyncSession, me: User, branch: Branch, entry_id: uuid.UUID, data: ExpenseIn) -> ExpenseOut:
    e = await _own_entry(db, branch, entry_id)
    emp, description = await _check_expense(db, branch, data)
    _apply(e, data, emp, description)
    await db.commit()
    await db.refresh(e)
    return expense_out(e, [])


async def delete_expense(db: AsyncSession, me: User, branch: Branch, entry_id: uuid.UUID) -> None:
    e = await _own_entry(db, branch, entry_id)
    audit.record(db, me, "Delete", "Expense", f"Удалён расход {e.amount} TJS за {e.date}", branch=branch)
    await db.delete(e)
    await db.commit()


async def journal_for(db: AsyncSession, branch_id: uuid.UUID, date_from: date, date_to: date) -> tuple[list, list]:
    """Расходы периода для отчёта: зарплаты — по сотрудникам, остальное — по категориям."""
    rows = (
        await db.execute(
            select(ExpenseEntry)
            .where(ExpenseEntry.branch_id == branch_id, ExpenseEntry.date >= date_from, ExpenseEntry.date <= date_to)
            .order_by(ExpenseEntry.date)
        )
    ).scalars()
    salaries: dict[str, dict] = {}
    count: dict[str, int] = defaultdict(int)
    other: dict[str, dict] = {}
    items: dict[str, list[str]] = defaultdict(list)
    for e in rows:
        if e.category == "salary" and e.employee_id:
            key = str(e.employee_id)
            count[key] += 1
            line = salaries.setdefault(key, {
                "id": f"sal_{key}", "employeeId": key, "employeeName": e.employee_name or "",
                "role": e.employee_role or "mentor", "amount": 0, "note": "",
            })
            line["amount"] += e.amount
        else:
            line = other.setdefault(e.category, {"id": f"rexp_{e.category}", "category": e.category, "amount": 0, "note": ""})
            line["amount"] += e.amount
            items[e.category].append(e.description)
    for key, line in salaries.items():
        if count[key] > 1:
            line["note"] = f"{count[key]} выплаты"
    for cat, line in other.items():
        uniq = list(dict.fromkeys(x for x in items[cat] if x))
        line["note"] = ", ".join(uniq[:3]) + (f" и ещё {len(uniq) - 3}" if len(uniq) > 3 else "")
    return list(other.values()), list(salaries.values())


# ---------- Отчёт бухгалтера ----------
async def refresh(db: AsyncSession, branch: Branch, r: AccountantReport) -> AccountantReport:
    """Черновик и возвращённый отчёт пересобираются: могли появиться новые оплаты и расходы."""
    if r.status in ("draft", "returned"):
        r.income, r.payments_count = await period_income(db, branch, r.date_from, r.date_to)
        r.expenses, r.salaries = await journal_for(db, branch.id, r.date_from, r.date_to)
    return r


async def accountant_reports(db: AsyncSession, branch: Branch) -> list[AccountantReport]:
    rows = list(
        (
            await db.execute(
                select(AccountantReport)
                .where(AccountantReport.branch_id == branch.id)
                .order_by(AccountantReport.created_at.desc())
            )
        ).scalars()
    )
    for r in rows:
        await refresh(db, branch, r)
    await db.commit()
    return rows


async def create_report(db: AsyncSession, me: User, branch: Branch, date_from: date, date_to: date) -> AccountantReport:
    if date_from > date_to:
        raise ApiError(422, "VALIDATION_ERROR", "Дата «с» позже даты «по»")
    if date_to > today(branch):
        raise ApiError(422, "VALIDATION_ERROR", "Дата «по» не может быть в будущем")
    r = AccountantReport(
        branch_id=branch.id, month=date_to.strftime("%Y-%m"), status="draft", accountant_name=me.name,
        date_from=date_from, date_to=date_to, comment="",
    )
    await refresh(db, branch, r)
    db.add(r)
    await db.commit()
    await db.refresh(r)
    return r


async def own_report(db: AsyncSession, branch: Branch, report_id: uuid.UUID) -> AccountantReport:
    r = await db.get(AccountantReport, report_id)
    if r is None or r.branch_id != branch.id:
        raise ApiError(404, "ENTITY_NOT_FOUND", "Отчёт не найден")
    return r


async def save_comment(db: AsyncSession, branch: Branch, report_id: uuid.UUID, comment: str) -> AccountantReport:
    r = await own_report(db, branch, report_id)
    if r.status in ("sent", "accepted"):
        raise ApiError(409, "CONFLICT", "Отправленный отчёт нельзя менять")
    r.comment = comment.strip()
    await refresh(db, branch, r)
    await db.commit()
    await db.refresh(r)
    return r


async def send_report(db: AsyncSession, me: User, branch: Branch, report_id: uuid.UUID) -> AccountantReport:
    r = await own_report(db, branch, report_id)
    if r.status in ("sent", "accepted"):
        raise ApiError(409, "CONFLICT", "Отчёт уже отправлен")
    await refresh(db, branch, r)  # последний снимок цифр
    r.status, r.sent_at, r.director_comment = "sent", datetime.now(UTC), None
    directors = (
        await db.execute(select(User.id).where(User.branch_id == branch.id, User.role == "director"))
    ).scalars()
    notify(db, list(directors), "Отчёт бухгалтера", f"{me.name}: период {r.date_from} — {r.date_to}",
           link=link_for("director", "reports"))
    audit.record(db, me, "Update", "AccountantReport", f"Отправлен отчёт бухгалтера {r.date_from} — {r.date_to}",
                 branch=branch, entity_id=r.id)
    await db.commit()
    await db.refresh(r)
    return r


async def director_reports(db: AsyncSession, branch_id: uuid.UUID) -> list[AccountantReport]:
    rows = await db.execute(
        select(AccountantReport)
        .where(AccountantReport.branch_id == branch_id, AccountantReport.status != "draft")
        .order_by(AccountantReport.sent_at.desc().nulls_last())
    )
    return list(rows.scalars())


async def review(db: AsyncSession, director: User, report_id: uuid.UUID, accept: bool, comment: str) -> AccountantReport:
    r = await db.get(AccountantReport, report_id)
    if r is None or r.branch_id != director.branch_id or r.status != "sent":
        raise ApiError(404, "ENTITY_NOT_FOUND", "Отчёт не найден или уже рассмотрен")
    if not accept and not comment.strip():
        raise ApiError(422, "VALIDATION_ERROR", "Напишите, что исправить")
    r.status = "accepted" if accept else "returned"
    r.director_comment = comment.strip() or None
    r.reviewed_at = datetime.now(UTC)
    accountants = (
        await db.execute(select(User.id).where(User.branch_id == r.branch_id, User.role == "accountant"))
    ).scalars()
    notify(db, list(accountants), "Отчёт принят" if accept else "Отчёт вернули на исправление",
           comment.strip(), kind="success" if accept else "warning", link=link_for("accountant", "reports"))
    audit.record(db, director, "Update", "AccountantReport",
                 f"Отчёт бухгалтера {'принят' if accept else 'возвращён'}: {r.date_from} — {r.date_to}",
                 branch=director.branch, entity_id=r.id)
    await db.commit()
    await db.refresh(r)
    return r


# ---------- Инвентаризация ----------
def item_out(i: InventoryItem) -> InventoryOut:
    return InventoryOut(
        id=i.id, branch_id=i.branch_id, inv_no=i.inv_no, name=i.name, category=i.category, quantity=i.quantity,
        unit_price=i.unit_price, location=i.location, responsible=i.responsible, status=i.status,
        purchased_at=i.purchased_at, note=i.note,
        last_check=LastCheck(at=i.last_check_at, found=bool(i.last_check_found)) if i.last_check_at else None,
    )


def check_out(c: InventoryCheck) -> InventoryCheckOut:
    return InventoryCheckOut(id=c.id, at=c.created_at, by=c.by, total=c.total, found=c.found, missing=c.missing)


async def inventory(db: AsyncSession, branch_id: uuid.UUID) -> tuple[list[InventoryItem], list[InventoryCheck]]:
    items = await db.execute(select(InventoryItem).where(InventoryItem.branch_id == branch_id).order_by(InventoryItem.inv_seq))
    checks = await db.execute(
        select(InventoryCheck).where(InventoryCheck.branch_id == branch_id).order_by(InventoryCheck.created_at.desc())
    )
    return list(items.scalars()), list(checks.scalars())


async def add_item(db: AsyncSession, me: User, branch_id: uuid.UUID, data: InventoryIn) -> InventoryItem:
    # свой номер в филиале; блокировка — чтобы два бухгалтера не получили один номер
    await db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"inv:{branch_id}"})
    last = await db.scalar(select(func.max(InventoryItem.inv_seq)).where(InventoryItem.branch_id == branch_id))
    seq = (last or 0) + 1
    item = InventoryItem(branch_id=branch_id, inv_seq=seq, inv_no=f"INV-{seq:04d}", **_clean(data.model_dump()))
    db.add(item)
    audit.record(db, me, "Create", "Inventory", f"Имущество {item.inv_no}: {item.name}", branch=me.branch)
    await db.commit()
    await db.refresh(item)
    return item


def _clean(d: dict) -> dict:
    return {k: (v.strip() if isinstance(v, str) else v) for k, v in d.items()}


async def update_item(db: AsyncSession, branch_id: uuid.UUID, item_id: uuid.UUID, data: InventoryPatchIn) -> InventoryItem:
    item = await db.get(InventoryItem, item_id)
    if item is None or item.branch_id != branch_id:
        raise ApiError(404, "ENTITY_NOT_FOUND", "Позиция не найдена")
    for k, v in _clean(data.model_dump(exclude_unset=True)).items():
        if v is not None:
            setattr(item, k, v)
    await db.commit()
    await db.refresh(item)
    return item


async def run_check(db: AsyncSession, me: User, branch_id: uuid.UUID, results: dict[str, bool]) -> InventoryCheck:
    """Сверка: по каждой позиции (кроме списанных) — нашли или нет."""
    items = [i for i in (await inventory(db, branch_id))[0] if i.status != "written_off"]
    if any(str(i.id) not in results for i in items):
        raise ApiError(422, "VALIDATION_ERROR", "Отметьте все позиции: есть или нет")
    now = datetime.now(UTC)
    missing = []
    for i in items:
        found = bool(results[str(i.id)])
        i.last_check_at, i.last_check_found = now, found
        if not found:
            missing.append({"id": str(i.id), "invNo": i.inv_no, "name": i.name})
    check = InventoryCheck(branch_id=branch_id, by=me.name, total=len(items), found=len(items) - len(missing), missing=missing)
    db.add(check)
    await db.commit()
    await db.refresh(check)
    return check
