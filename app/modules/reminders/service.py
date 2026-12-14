"""Напоминания по времени: «урок через 30 минут» и «оплата заканчивается».

Раз в минуту фоновая задача (main.py → reminders_loop) вызывает run_once():
  1. Онлайн-урок начнётся в ближайшие 30 минут → ученикам группы и ментору.
  2. С 25-го числа до конца месяца → ученикам, кто ещё не оплатил следующий месяц.
Повтор не страшен: таблица reminders_sent помнит, кому что уже отправили.
"""

import asyncio
import logging
import uuid
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import SessionLocal
from app.modules.branches.models import Branch
from app.modules.groups.models import Group
from app.modules.learning.models import Lesson
from app.modules.live.models import LiveSession
from app.modules.notifications.service import link_for, notify
from app.modules.payments.models import Payment
from app.modules.payments.service import MONTHLY_FEE
from app.modules.reminders.models import ReminderSent
from app.modules.users.models import User

log = logging.getLogger(__name__)

LESSON_AHEAD = timedelta(minutes=30)
PAY_FROM_DAY = 25  # с какого числа напоминаем про оплату следующего месяца
MONTHS = ["январь", "февраль", "март", "апрель", "май", "июнь",
          "июль", "август", "сентябрь", "октябрь", "ноябрь", "декабрь"]


async def _mark(db: AsyncSession, user_ids: list[uuid.UUID], key: str) -> list[uuid.UUID]:
    """Отмечает «отправлено» и возвращает только тех, кому ещё НЕ отправляли."""
    if not user_ids:
        return []
    stmt = (
        insert(ReminderSent)
        .values([{"user_id": uid, "key": key} for uid in user_ids])
        .on_conflict_do_nothing()
        .returning(ReminderSent.user_id)
    )
    return list((await db.execute(stmt)).scalars())


async def _tz(db: AsyncSession, branch_id: uuid.UUID | None) -> ZoneInfo:
    branch = await db.get(Branch, branch_id) if branch_id else None
    return ZoneInfo(branch.time_zone if branch and branch.time_zone else "Asia/Dushanbe")


async def lesson_reminders(db: AsyncSession, now: datetime) -> int:
    """Онлайн-уроки, которые начнутся в ближайшие 30 минут."""
    sessions = (await db.execute(
        select(LiveSession).where(
            LiveSession.is_cancelled.is_(False),
            LiveSession.starts_at > now,
            LiveSession.starts_at <= now + LESSON_AHEAD,
        )
    )).scalars().all()
    sent = 0
    for s in sessions:
        group = await db.get(Group, s.group_id)
        if group is None:
            continue
        students = list((await db.execute(
            select(User.id).where(User.group_id == group.id, User.role == "student", User.is_blocked.is_(False))
        )).scalars())
        lesson = await db.get(Lesson, s.lesson_id)
        title = lesson.title if lesson else "Онлайн-урок"
        when = s.starts_at.astimezone(await _tz(db, group.branch_id)).strftime("%H:%M")

        fresh = await _mark(db, students, f"live:{s.id}")
        notify(db, fresh, "Урок через 30 минут", f"{title} — в {when}", link=link_for("student", "live"))
        sent += len(fresh)
        if group.mentor_id:
            fresh = await _mark(db, [group.mentor_id], f"live:{s.id}")
            notify(db, fresh, "Урок через 30 минут", f"{group.name}: {title} — в {when}", link=link_for("mentor", "live"))
            sent += len(fresh)
    return sent


async def payment_reminders(db: AsyncSession, now: datetime) -> int:
    """С 25-го числа — ученикам, кто ещё не оплатил следующий месяц полностью."""
    local = now.astimezone(ZoneInfo("Asia/Dushanbe"))
    if local.day < PAY_FROM_DAY:
        return 0
    year, month = (local.year + 1, 1) if local.month == 12 else (local.year, local.month + 1)
    key_month = f"{year}-{month:02d}"
    paid = (
        select(Payment.student_id)
        .where(Payment.month == key_month, Payment.student_id.is_not(None))
        .group_by(Payment.student_id)
        .having(func.sum(Payment.amount) >= MONTHLY_FEE)
    )
    debtors = list((await db.execute(
        select(User.id).where(
            User.role == "student", User.is_blocked.is_(False), User.group_id.is_not(None),
            User.id.not_in(paid),
        )
    )).scalars())
    fresh = await _mark(db, debtors, f"pay:{key_month}")
    notify(db, fresh, "Оплата заканчивается",
           f"Оплата за {MONTHS[month - 1]} {year}: {MONTHLY_FEE} TJS. Оплатите у администратора до 1-го числа.",
           kind="warning")
    return len(fresh)


async def run_once(db: AsyncSession, now: datetime | None = None) -> int:
    """Один проход: все напоминания, один commit. Возвращает, сколько отправлено."""
    now = now or datetime.now(UTC)
    sent = await lesson_reminders(db, now) + await payment_reminders(db, now)
    await db.commit()
    return sent


async def reminders_loop(every_seconds: int = 60) -> None:
    """Фоновая задача: раз в минуту. Ошибка одного прохода не останавливает цикл."""
    while True:
        try:
            async with SessionLocal() as db:
                await run_once(db)
        except Exception:  # noqa: BLE001 — логируем и пробуем на следующей минуте
            log.exception("Напоминания: ошибка прохода")
        await asyncio.sleep(every_seconds)
