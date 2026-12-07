"""Демо-данные для разработки — как в моках фронтенда.

Запуск:  python -m app.scripts.seed_dev
Пароль у всех: password1.

Что создаётся:
- 7 филиалов (Душанбе, Худжанд, Бохтар, Куляб, Истаравшан, Хорог, Пенджикент);
- демо-аккаунты для кнопок входа (superadmin, director, mentor, student ...);
- директора, администраторы, бухгалтеры, уборщики, продажи и менторы филиалов;
- 46 учеников в Душанбе (2 заблокированы).

Повторный запуск ничего не ломает и не удаляет: кто уже есть — пропускается.
Имена всегда одни и те же (random с фиксированным seed), поэтому повтор не плодит дубли.
- курс «Fullstack + AI» (3 модуля, 36 уроков) и 6 курсов «скоро».
Группы и оплаты добавятся на своих этапах.
"""

import asyncio
import random
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.core.config import settings
from app.core.database import SessionLocal, engine
from app.core.security import hash_password
from app.modules.branches.models import Branch
from app.scripts.seed_learning import seed_learning
from app.modules.users import repository as users_repo
from app.modules.users.models import User, UserRole

PASSWORD = "password1"

# (название, статус, адрес) — как branchSeed в mocks/db.ts
BRANCHES = [
    ("Душанбе", "active", "пр. Рудаки, 84"),
    ("Худжанд", "active", "ул. Ленина, 112"),
    ("Бохтар", "active", "ул. Вахдат, 15"),
    ("Куляб", "active", "ул. Сомони, 41"),
    ("Истаравшан", "active", "ул. Шарк, 7"),
    ("Хорог", "suspended", "ул. Ленина, 20"),
    ("Пенджикент", "draft", "ул. Рудаки, 3"),
]

# Демо-кнопки входа (LoginPage.tsx): (почта, имя, роль, доп. роли, филиал, телефон)
DEMO_USERS = [
    ("superadmin@donish.tj", "Super Admin", "super_admin", [], None, None),
    ("director@donish.tj", "Директор Душанбе", "director", [], "Душанбе", None),
    ("administrator@donish.tj", "Администратор Душанбе", "administrator", [], "Душанбе", None),
    ("mentor@donish.tj", "Mentor", "mentor", [], "Душанбе", None),
    ("student@donish.tj", "Student", "student", [], "Душанбе", "+992900000001"),
    ("accountant@donish.tj", "Бухгалтер Душанбе", "accountant", [], "Душанбе", None),
    ("cleaner@donish.tj", "Уборщик Душанбе", "cleaner", [], "Душанбе", None),
    ("sales@donish.tj", "Продажи Душанбе", "sales", [], "Душанбе", None),
    ("farhod.nazarov@donish.tj", "Фарход Назаров", "partner", [], None, None),
    ("director.mentor@donish.tj", "Директор + Ментор", "director", ["mentor"], "Душанбе", None),
]

FIRST_NAMES = [
    "Фаридун", "Мадина", "Сухроб", "Нигина", "Бехруз", "Зарина", "Фирдавс", "Шахзода",
    "Умед", "Тахмина", "Далер", "Парвина", "Исмоил", "Мехрона", "Рустам", "Сабрина",
    "Джамшед", "Манижа", "Комрон", "Ситора", "Амир", "Фарангис", "Хуршед", "Дилноза",
    "Шерзод", "Лола", "Азиз", "Гулноза", "Рахим", "Малика",
]
LAST_NAMES = [
    "Рахимов", "Саидов", "Назаров", "Каримов", "Шарипов", "Юсупов", "Ахмедов", "Мирзоев",
    "Холов", "Набиев", "Иброгимов", "Гафуров", "Давлатов", "Сафаров", "Ашуров", "Раджабов",
    "Камолов", "Хасанов", "Бобоев", "Абдуллоев",
]
FEMALE = {
    "Мадина", "Нигина", "Зарина", "Шахзода", "Тахмина", "Парвина", "Мехрона", "Сабрина",
    "Манижа", "Ситора", "Фарангис", "Дилноза", "Лола", "Гулноза", "Малика",
}
TRANSLIT = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "yo", "ж": "zh",
    "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o",
    "п": "p", "р": "r", "с": "s", "т": "t", "у": "u", "ф": "f", "х": "kh", "ц": "ts",
    "ч": "ch", "ш": "sh", "щ": "sh", "ы": "y", "э": "e", "ю": "yu", "я": "ya", "ь": "",
    "ъ": "",
}


def latin(text: str) -> str:
    return "".join(TRANSLIT.get(ch, ch) for ch in text.lower())


class People:
    """Генератор людей. Фиксированный seed → при каждом запуске те же имена и телефоны."""

    def __init__(self) -> None:
        self.rnd = random.Random(42)
        self.counter = 0
        self.now = datetime.now(UTC)

    def next(self, role: str) -> dict:
        first = FIRST_NAMES[self.counter % len(FIRST_NAMES)]
        last = self.rnd.choice(LAST_NAMES) + ("а" if first in FEMALE else "")
        self.counter += 1
        phone = (
            f"+992 9{self.rnd.randint(1, 9)} {self.rnd.randint(100, 999)} "
            f"{self.rnd.randint(10, 99)} {self.counter:02d}"
        )
        return {
            "name": f"{first} {last}",
            "first_name": first,
            "last_name": last,
            # сотрудник входит по логину, ученик — по телефону
            "email": None
            if role == "student"
            else f"{latin(first)}.{latin(last)}{self.counter}@donish.tj",
            "phone": phone,
            "created_at": self.now - timedelta(days=self.rnd.randint(20, 200)),
            "last_active_at": self.now
            - timedelta(days=self.rnd.randint(0, 6), hours=self.rnd.randint(0, 12)),
        }


async def main() -> None:
    if settings.app_env == "production":
        raise SystemExit("Демо-данные на production не создаются")

    async with SessionLocal() as db:
        password_hash = hash_password(PASSWORD)
        created = {"branches": 0, "users": 0}

        # --- филиалы ---
        branches: dict[str, Branch] = {}
        for name, status, address in BRANCHES:
            branch = (await db.execute(select(Branch).where(Branch.name == name))).scalar_one_or_none()
            if branch is None:
                branch = Branch(
                    name=name,
                    status=status,
                    address=f"г. {name}, {address}",
                    phone="+992 37 000 00 00",
                    email=f"{latin(name)}@donish.tj",
                    description="Головной филиал Donish Academy"
                    if name == "Душанбе"
                    else f"Филиал Donish Academy в г. {name}",
                )
                db.add(branch)
                await db.flush()
                created["branches"] += 1
            branches[name] = branch

        async def add(role: str, branch: Branch | None, *, extra_roles=(), blocked=False, **person) -> None:
            if person.get("email"):
                if await users_repo.get_by_email(db, person["email"]):
                    return
            else:
                last9 = "".join(ch for ch in person["phone"] if ch.isdigit())[-9:]
                if await users_repo.get_student_by_phone(db, last9):
                    return
            db.add(
                User(
                    **person,
                    password_hash=password_hash,
                    role=role,
                    branch_id=branch.id if branch else None,
                    is_blocked=blocked,
                    language="ru",
                    theme="light",
                    xp=0,
                    denied_sections=[],
                    extra_roles=[UserRole(role=r) for r in extra_roles],
                )
            )
            await db.flush()
            created["users"] += 1

        # --- демо-кнопки входа ---
        for email, name, role, extra, branch_name, phone in DEMO_USERS:
            await add(
                role,
                branches.get(branch_name) if branch_name else None,
                extra_roles=extra,
                email=email,
                name=name,
                phone=phone,
            )

        # --- сотрудники филиалов (как в моках) ---
        people = People()
        for name, status, _ in BRANCHES:
            branch = branches[name]
            if status != "draft":
                await add("director", branch, **people.next("director"))
            if status == "active":
                for role in ("administrator", "accountant", "cleaner", "sales", "sales"):
                    await add(role, branch, **people.next(role))
                mentors = 4 if name == "Душанбе" else 2
                for _ in range(mentors):
                    await add("mentor", branch, **people.next("mentor"))

        # --- ученики Душанбе: 46, двое заблокированы ---
        for i in range(46):
            await add("student", branches["Душанбе"], blocked=i in (13, 37), **people.next("student"))

        # --- курсы, модули и уроки ---
        created["tracks"] = await seed_learning(db)

        await db.commit()
    await engine.dispose()
    print(
        f"Готово: филиалов создано {created['branches']}, людей создано {created['users']}, "
        f"курсов создано {created['tracks']}. "
        f"Пароль у всех — {PASSWORD}"
    )


if __name__ == "__main__":
    asyncio.run(main())
