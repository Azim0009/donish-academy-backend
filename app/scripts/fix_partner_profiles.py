"""Добавить профиль партнёра тем партнёрам, у кого его нет (например, Фарход из демо-данных).

Запуск:  python -m app.scripts.fix_partner_profiles
Ничего не удаляет и не меняет: только создаёт недостающие профили.
"""

import asyncio

import app.models  # noqa: F401 — все таблицы, чтобы связи между ними работали
from app.core.database import SessionLocal, engine
from app.scripts.seed_dev import ensure_partner_profiles


async def main() -> None:
    async with SessionLocal() as db:
        created = await ensure_partner_profiles(db)
        await db.commit()
    await engine.dispose()
    print(f"Создано профилей партнёра: {created}")


if __name__ == "__main__":
    asyncio.run(main())
