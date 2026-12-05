"""Запросы к таблице users. Только работа с базой — без правил бизнеса."""

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.users.models import User


async def get_by_id(db: AsyncSession, user_id: uuid.UUID) -> User | None:
    return await db.get(User, user_id)


async def get_by_email(db: AsyncSession, email: str) -> User | None:
    res = await db.execute(select(User).where(func.lower(User.email) == email.lower()))
    return res.scalar_one_or_none()


async def get_student_by_phone(db: AsyncSession, last9: str) -> User | None:
    """Ученика ищем по последним 9 цифрам: «+992 900 00 00 01» = «900000001»."""
    digits = func.regexp_replace(User.phone, r"\D", "", "g")
    res = await db.execute(
        select(User).where(User.role == "student", func.right(digits, 9) == last9).limit(1)
    )
    return res.scalar_one_or_none()
