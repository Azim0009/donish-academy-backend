"""Демо-пользователи для разработки — как демо-кнопки входа во фронтенде.

Запуск:  python -m app.scripts.seed_dev
Пароль у всех: password1. Повторный запуск ничего не ломает (кого нет — создаст).
Полный seed (группы, курсы, оплаты) — на этапе 3.
"""

import asyncio

from sqlalchemy import select

from app.core.config import settings
from app.core.database import SessionLocal, engine
from app.core.security import hash_password
from app.modules.branches.models import Branch
from app.modules.users.models import User, UserRole

PASSWORD = "password1"

# (почта, имя, основная роль, доп. роли, в филиале?, телефон)
USERS = [
    ("superadmin@donish.tj", "Super Admin", "super_admin", [], False, None),
    ("director@donish.tj", "Директор Душанбе", "director", [], True, None),
    ("administrator@donish.tj", "Администратор Душанбе", "administrator", [], True, None),
    ("mentor@donish.tj", "Mentor", "mentor", [], True, None),
    ("student@donish.tj", "Student", "student", [], True, "+992900000001"),
    ("accountant@donish.tj", "Бухгалтер Душанбе", "accountant", [], True, None),
    ("cleaner@donish.tj", "Уборщик Душанбе", "cleaner", [], True, None),
    ("sales@donish.tj", "Продажи Душанбе", "sales", [], True, None),
    ("farhod.nazarov@donish.tj", "Фарход Назаров", "partner", [], False, None),
    ("director.mentor@donish.tj", "Директор + Ментор", "director", ["mentor"], True, None),
]


async def main() -> None:
    if settings.app_env == "production":
        raise SystemExit("Демо-пользователи на production не создаются")
    async with SessionLocal() as db:
        branch = (
            await db.execute(select(Branch).where(Branch.name == "Душанбе"))
        ).scalar_one_or_none()
        if branch is None:
            branch = Branch(
                name="Душанбе",
                address="г. Душанбе",
                phone="+992 900 00 00 00",
                email="dushanbe@donish.tj",
                status="active",
            )
            db.add(branch)
            await db.flush()

        password_hash = hash_password(PASSWORD)
        created = 0
        for email, name, role, extra, in_branch, phone in USERS:
            exists = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
            if exists:
                continue
            user = User(
                email=email,
                phone=phone,
                name=name,
                password_hash=password_hash,
                role=role,
                branch_id=branch.id if in_branch else None,
                is_blocked=False,
                language="ru",
                theme="light",
                xp=0,
                denied_sections=[],
                extra_roles=[UserRole(role=r) for r in extra],
            )
            db.add(user)
            created += 1
        await db.commit()
    await engine.dispose()
    print(f"Готово: создано {created}, пароль у всех — {PASSWORD}")


if __name__ == "__main__":
    asyncio.run(main())
