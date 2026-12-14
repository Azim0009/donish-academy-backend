"""Правила оплат: приём, квитанции, долги за месяц."""

import uuid
from datetime import date

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import storage
from app.core.responses import ApiError
from app.modules.audit import service as audit
from app.modules.branches.models import Branch
from app.modules.groups.models import Group
from app.modules.payments.models import Payment
from app.modules.payments.schemas import PaymentIn, PaymentOut, PaymentRow, PaymentsMonth
from app.modules.notifications.service import notify
from app.modules.users.models import User

# стоимость курса в месяц (TJS) — как MONTHLY_FEE во фронтенде; потом настройка филиала
MONTHLY_FEE = 600
# фото чека — до 3 МБ
CHECK_MAX_MB = 3


def payment_out(p: Payment, branch_name: str) -> PaymentOut:
    return PaymentOut(
        id=p.id,
        student_id=p.student_id,
        student_name=p.student_name,
        month=p.month,
        amount=p.amount,
        method=p.method,
        note=p.note,
        received_by_name=p.received_by_name,
        created_at=p.created_at,
        receipt_no=p.receipt_no,
        branch_name=branch_name,
        group_name=p.group_name,
        check_photo=storage.signed_url(p.check_photo),
    )


async def _next_receipt(db: AsyncSession, year: int) -> int:
    """Следующий номер квитанции за год.

    Блокировка pg_advisory_xact_lock: два администратора одновременно не получат
    один номер — второй подождёт, пока первый закончит транзакцию.
    """
    await db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": 2026_0601 + year})
    last = await db.scalar(select(func.max(Payment.receipt_seq)).where(Payment.receipt_year == year))
    return (last or 0) + 1


async def accept(db: AsyncSession, admin: User, data: PaymentIn) -> Payment:
    student = await db.get(User, data.student_id)
    if student is None or student.role != "student" or student.branch_id != admin.branch_id:
        raise ApiError(404, "ENTITY_NOT_FOUND", "Ученик не найден")
    photo = None
    if data.method != "cash":
        # перевод без фото чека не принимаем: по чеку потом сверяют деньги
        if data.method == "transfer" and not data.check_photo:
            raise ApiError(422, "VALIDATION_ERROR", "Прикрепите фото чека перевода", {"checkPhoto": "Нужно фото чека"})
        if data.check_photo:
            photo = storage.save_image(
                data.check_photo, f"checks/{admin.branch_id}", public=False, max_mb=CHECK_MAX_MB, field="checkPhoto"
            )
    year = date.today().year
    seq = await _next_receipt(db, year)
    group = await db.get(Group, student.group_id) if student.group_id else None
    payment = Payment(
        branch_id=admin.branch_id,
        student_id=student.id,
        student_name=student.name,
        group_name=group.name if group else None,
        month=data.month,
        amount=data.amount,
        method=data.method,
        note=data.note.strip(),
        check_photo=photo,
        received_by_id=admin.id,
        received_by_name=admin.name,
        receipt_year=year,
        receipt_seq=seq,
        receipt_no=f"DA-{year}-{seq:05d}",
    )
    db.add(payment)
    notify(db, student.id, "Оплата принята", f"{data.amount} TJS за {data.month} · чек {payment.receipt_no}", kind="success")
    audit.record(
        db, admin, "Create", "Payment",
        f"Оплата {payment.receipt_no}: {student.name}, {data.amount} TJS за {data.month}",
        branch=admin.branch, entity_id=student.id,
    )
    await db.commit()
    await db.refresh(payment)
    return payment


async def month_table(db: AsyncSession, branch: Branch, month: str) -> PaymentsMonth:
    """Кто сколько заплатил за месяц: оплачено / частично / не оплачено."""
    students = list(
        (
            await db.execute(
                select(User)
                .where(User.branch_id == branch.id, User.role == "student", User.is_blocked.is_(False))
                .order_by(User.name)
            )
        ).scalars()
    )
    pays = list(
        (
            await db.execute(
                select(Payment)
                .where(Payment.branch_id == branch.id, Payment.month == month)
                .order_by(Payment.created_at.desc())
            )
        ).scalars()
    )
    rows = []
    for s in students:
        mine = [p for p in pays if p.student_id == s.id]
        paid = sum(p.amount for p in mine)
        rows.append(
            PaymentRow(
                student_id=s.id,
                name=s.name,
                phone=s.phone or "",
                group_name=s.group.name if s.group else None,
                paid=paid,
                state="paid" if paid >= MONTHLY_FEE else "partial" if paid > 0 else "unpaid",
                payments=[payment_out(p, branch.name) for p in mine],
            )
        )
    return PaymentsMonth(
        month=month,
        fee=MONTHLY_FEE,
        rows=rows,
        collected=sum(r.paid for r in rows),
        expected=len(rows) * MONTHLY_FEE,
    )


def branch_of(admin: User) -> Branch:
    if admin.branch is None:
        raise ApiError(403, "FORBIDDEN", "Вы не привязаны к филиалу")
    return admin.branch


async def student_in_branch(db: AsyncSession, admin: User, student_id: uuid.UUID) -> User:
    student = await db.get(User, student_id)
    if student is None or student.role != "student" or student.branch_id != admin.branch_id:
        raise ApiError(404, "ENTITY_NOT_FOUND", "Ученик не найден")
    return student
