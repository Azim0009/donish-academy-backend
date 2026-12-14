"""Напоминания по времени: «урок через 30 минут» и «оплата заканчивается»."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.core.database import SessionLocal
from app.modules.payments.models import Payment
from app.modules.reminders.service import lesson_reminders, run_once
from app.modules.users.models import User
from tests.test_live import L, prepare, session_body

N = "/api/v1/notifications"


async def titles(client, headers):
    return [n["title"] for n in (await client.get(N, headers=headers)).json()["data"]]


async def tick(now=None):
    async with SessionLocal() as db:
        return await run_once(db, now)


async def lessons_tick():
    async with SessionLocal() as db:
        sent = await lesson_reminders(db, datetime.now(UTC))
        await db.commit()
        return sent


async def test_lesson_in_30_minutes(client):
    c, group, hm, hs = await prepare(client)
    soon = (datetime.now(UTC) + timedelta(minutes=20)).isoformat()
    later = (datetime.now(UTC) + timedelta(hours=3)).isoformat()
    assert (await client.post(L, json=session_body(c, group, startsAt=soon), headers=hm)).status_code == 201
    assert (await client.post(L, json=session_body(c, group, startsAt=later), headers=hm)).status_code == 201

    assert await lessons_tick() == 2  # ученик + ментор
    # ученик и ментор получили по одному напоминанию — только про ближайший урок
    assert (await titles(client, hs)).count("Урок через 30 минут") == 1
    assert (await titles(client, hm)).count("Урок через 30 минут") == 1

    # следующая минута — повторно не присылаем
    assert await lessons_tick() == 0
    assert (await titles(client, hs)).count("Урок через 30 минут") == 1


async def test_payment_reminder_from_25th(client):
    c, group, hm, hs = await prepare(client)
    dec_10 = datetime(2026, 12, 10, 9, 0, tzinfo=UTC)
    dec_26 = datetime(2026, 12, 26, 9, 0, tzinfo=UTC)

    await tick(dec_10)
    assert "Оплата заканчивается" not in await titles(client, hs)

    await tick(dec_26)
    await tick(dec_26)  # второй проход в тот же день — без повтора
    notes = (await client.get(N, headers=hs)).json()["data"]
    pay = [n for n in notes if n["title"] == "Оплата заканчивается"]
    assert len(pay) == 1 and "январь 2027" in pay[0]["body"]


async def test_paid_student_gets_no_payment_reminder(client):
    c, group, hm, hs = await prepare(client)
    async with SessionLocal() as db:
        # тот самый ученик, под которым входит тест (в базе есть и другой ученик)
        student = await db.scalar(select(User).where(User.name == "Ученик Группы"))
        db.add(Payment(branch_id=student.branch_id, student_id=student.id, student_name=student.name,
                       group_name="FS-01", month="2027-01", amount=600, method="cash", note="",
                       received_by_name="Тест", receipt_year=2026, receipt_seq=1, receipt_no="DA-2026-99999"))
        await db.commit()
    await tick(datetime(2026, 12, 26, 9, 0, tzinfo=UTC))
    assert "Оплата заканчивается" not in await titles(client, hs)
