"""Правила отчёта директора и проверки его SuperAdmin."""

import uuid
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.responses import ApiError
from app.modules.accounting import service as acc
from app.modules.accounting.models import AccountantReport
from app.modules.analytics import service as an
from app.modules.audit import service as audit
from app.modules.branches.models import Branch
from app.modules.groups.models import Group
from app.modules.notifications.service import notify
from app.modules.reports.models import BranchReport
from app.modules.reports.schemas import ReportUpdateIn
from app.modules.users.models import User


def _bounds(branch: Branch, d_from: date, d_to: date) -> tuple[datetime, datetime]:
    tz = ZoneInfo(branch.time_zone or an.TZ)
    return (
        datetime.combine(d_from, time.min, tz).astimezone(UTC),
        datetime.combine(d_to + timedelta(days=1), time.min, tz).astimezone(UTC),
    )


async def live_metrics(db: AsyncSession, branch: Branch, d_from: date, d_to: date) -> dict:
    """Показатели филиала: ученики, новые, ушедшие, группы, менторы, прогресс, сколько оплатили."""
    start, end = _bounds(branch, d_from, d_to)
    students = list((await db.execute(select(User).where(User.branch_id == branch.id, User.role == "student"))).scalars())
    progress = [p for _, p in (await an.student_progress(db, [branch.id])).values()]
    paid = await an.paid_students(db, [branch.id], start, end)
    return {
        "students": len(students),
        "newStudents": sum(1 for u in students if start <= u.created_at < end),
        "leftStudents": sum(1 for u in students if u.is_blocked),
        "groups": await db.scalar(select(func.count()).select_from(Group).where(Group.branch_id == branch.id)),
        "mentors": await db.scalar(select(func.count()).where(User.branch_id == branch.id, User.role == "mentor")),
        "avgProgress": round(sum(progress) / len(progress)) if progress else 0,
        "paidStudents": paid.get(branch.id, 0),
    }


async def _money(db: AsyncSession, branch: Branch, d_from: date, d_to: date) -> tuple[int, list]:
    """Деньги за период: из принятого отчёта бухгалтера за те же даты, иначе из оплат и журнала."""
    accepted = await db.scalar(
        select(AccountantReport).where(
            AccountantReport.branch_id == branch.id, AccountantReport.status == "accepted",
            AccountantReport.date_from == d_from, AccountantReport.date_to == d_to,
        )
    )
    if accepted:
        income, expenses, salaries = accepted.income, accepted.expenses, accepted.salaries
    else:
        income, _ = await acc.period_income(db, branch, d_from, d_to)
        expenses, salaries = await acc.journal_for(db, branch.id, d_from, d_to)
    stamp = int(datetime.now(UTC).timestamp())
    lines = []
    if salaries:
        lines.append({"id": f"exp_{stamp}_sal", "category": "salary",
                      "amount": sum(s["amount"] for s in salaries), "note": f"Зарплаты ({len(salaries)} сотр.)"})
    lines += [{**e, "id": f"exp_{stamp}_{i}"} for i, e in enumerate(expenses)]
    return income, lines


async def create(db: AsyncSession, director: User, d_from: date, d_to: date) -> BranchReport:
    branch = director.branch
    if d_from > d_to:
        raise ApiError(422, "VALIDATION_ERROR", "Дата «с» позже даты «по»")
    if d_to > acc.today(branch):
        raise ApiError(422, "VALIDATION_ERROR", "Дата «по» не может быть в будущем")
    income, expenses = await _money(db, branch, d_from, d_to)
    r = BranchReport(
        branch_id=branch.id, branch_name=branch.name, director_name=director.name, month=d_to.strftime("%Y-%m"),
        date_from=d_from, date_to=d_to, status="draft", metrics=await live_metrics(db, branch, d_from, d_to),
        income=income, expenses=expenses, achievements="", problems="", plans="",
    )
    db.add(r)
    await db.commit()
    await db.refresh(r)
    return r


async def own(db: AsyncSession, director: User, report_id: uuid.UUID, *, editable: bool = False) -> BranchReport:
    r = await db.get(BranchReport, report_id)
    if r is None or r.branch_id != director.branch_id:
        raise ApiError(404, "ENTITY_NOT_FOUND", "Отчёт не найден")
    if editable and r.status in ("sent", "accepted"):
        raise ApiError(409, "CONFLICT", "Отправленный отчёт нельзя менять")
    return r


async def update(db: AsyncSession, director: User, report_id: uuid.UUID, data: ReportUpdateIn) -> BranchReport:
    r = await own(db, director, report_id, editable=True)
    if data.expenses is not None:
        r.expenses = [e.model_dump() for e in data.expenses]
    for f in ("achievements", "problems", "plans"):
        if getattr(data, f) is not None:
            setattr(r, f, getattr(data, f).strip())
    await db.commit()
    await db.refresh(r)
    return r


async def refresh(db: AsyncSession, director: User, report_id: uuid.UUID) -> BranchReport:
    """Обновить показатели и доход на сегодня. Расходы директор правит сам."""
    r = await own(db, director, report_id, editable=True)
    r.metrics = await live_metrics(db, director.branch, r.date_from, r.date_to)
    r.income, _ = await _money(db, director.branch, r.date_from, r.date_to)
    await db.commit()
    await db.refresh(r)
    return r


async def send(db: AsyncSession, director: User, report_id: uuid.UUID) -> BranchReport:
    r = await own(db, director, report_id)
    if r.status in ("sent", "accepted"):
        raise ApiError(409, "CONFLICT", "Отчёт уже отправлен")
    if not (r.achievements.strip() or r.problems.strip() or r.plans.strip()):
        raise ApiError(422, "VALIDATION_ERROR", "Заполните хотя бы один текстовый блок")
    r.status, r.sent_at = "sent", datetime.now(UTC)
    admins = (await db.execute(select(User.id).where(User.role == "super_admin"))).scalars()
    notify(db, list(admins), f"Новый отчёт: {r.branch_name}",
           f"{r.director_name} прислал отчёт за {r.date_from:%d.%m} — {r.date_to:%d.%m.%Y}.",
           link=f"/super-admin/reports/{r.id}")
    audit.record(db, director, "Update", "Report", f"Отправлен отчёт за {r.date_from} — {r.date_to}",
                 branch=director.branch, entity_id=r.id)
    await db.commit()
    await db.refresh(r)
    return r


async def director_list(db: AsyncSession, branch_id: uuid.UUID) -> list[BranchReport]:
    rows = await db.execute(
        select(BranchReport).where(BranchReport.branch_id == branch_id)
        .order_by(BranchReport.date_to.desc(), BranchReport.created_at.desc())
    )
    return list(rows.scalars())


# ---------- SuperAdmin ----------
async def super_list(db: AsyncSession, month: str | None, status: str | None):
    """Отчёты (без черновиков) + филиалы, которые за месяц ещё не прислали + список месяцев."""
    sent = list((await db.execute(select(BranchReport).where(BranchReport.status != "draft"))).scalars())
    reports = sorted(
        (r for r in sent if (not month or r.month == month) and (not status or status == "all" or r.status == status)),
        key=lambda r: r.sent_at or r.created_at, reverse=True,
    )
    missing = []
    if month:
        reported = {r.branch_id for r in sent if r.month == month}
        branches = (await db.execute(select(Branch).where(Branch.status == "active"))).scalars()
        for b in branches:
            if b.id in reported or not await an.students_count(db, [b.id]):
                continue
            director = await db.scalar(
                select(User.name).where(User.branch_id == b.id, User.role == "director").order_by(User.created_at).limit(1)
            )
            missing.append({"branch_id": b.id, "branch_name": b.name, "director_name": director})
    months = sorted({r.month for r in sent}, reverse=True)
    return reports, missing, months


async def super_get(db: AsyncSession, report_id: uuid.UUID) -> tuple[BranchReport, BranchReport | None]:
    r = await db.get(BranchReport, report_id)
    if r is None or r.status == "draft":
        raise ApiError(404, "ENTITY_NOT_FOUND", "Отчёт не найден")
    previous = await db.scalar(
        select(BranchReport)
        .where(BranchReport.branch_id == r.branch_id, BranchReport.month < r.month, BranchReport.status != "draft")
        .order_by(BranchReport.month.desc())
        .limit(1)
    )
    return r, previous


async def decide(db: AsyncSession, admin: User, report_id: uuid.UUID, decision: str, comment: str) -> BranchReport:
    r = await db.get(BranchReport, report_id)
    if r is None or r.status == "draft":
        raise ApiError(404, "ENTITY_NOT_FOUND", "Отчёт не найден")
    if r.status != "sent":
        raise ApiError(409, "CONFLICT", "Отчёт уже рассмотрен")
    if decision == "returned" and not comment.strip():
        raise ApiError(422, "VALIDATION_ERROR", "Напишите, что исправить")
    r.status, r.review_comment, r.reviewed_at = decision, comment.strip() or None, datetime.now(UTC)
    directors = (await db.execute(select(User.id).where(User.branch_id == r.branch_id, User.role == "director"))).scalars()
    accepted = decision == "accepted"
    notify(db, list(directors), "Отчёт принят" if accepted else "Отчёт вернули на доработку",
           "SuperAdmin принял отчёт." if accepted else f"Комментарий: {comment.strip()}",
           kind="success" if accepted else "warning", link=f"/director/reports/{r.id}")
    audit.record(db, admin, "Update", "Report",
                 f"{'Принят' if accepted else 'Возвращён'} отчёт {r.branch_name} за {r.date_from} — {r.date_to}",
                 entity_id=r.id)
    await db.commit()
    await db.refresh(r)
    return r
