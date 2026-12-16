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

import app.models  # noqa: F401 — все таблицы, чтобы связи между ними работали
from app.core.config import settings
from app.core.database import SessionLocal, engine
from app.core.security import hash_password
from app.modules.branches.models import Branch
from app.modules.groups.models import Group
from app.modules.learning.models import CourseModule, Track
from app.modules.live.models import LiveSession
from app.modules.partners.models import Partner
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


# (название, расписание, формат, кабинет) — как группы в mocks/db.ts
GROUPS = [
    ("FS-01", "Пн/Ср/Пт · 14:00–16:00", "online", None),
    ("FS-02", "Пн/Ср/Пт · 09:00–11:00", "online", None),
    ("FS-03", "Вт/Чт/Сб · 16:30–18:30", "offline", "Кабинет 4 · пр. Рудаки, 84"),
    ("FS-04", "Вт/Чт/Сб · 10:00–12:00", "offline", "Кабинет 5 · пр. Рудаки, 84"),
]


async def seed_groups(db, branch: Branch) -> int:
    """4 группы курса Fullstack + AI. Демо-ментор ведёт FS-01 и FS-02, демо-ученик — в FS-01.
    Ученики филиала без группы распределяются по группам по очереди."""
    track = (
        await db.execute(select(Track).where(Track.title == "Fullstack + AI", Track.branch_id == branch.id))
    ).scalar_one()
    mentors = list(
        (
            await db.execute(
                select(User)
                .where(User.branch_id == branch.id, User.role == "mentor")
                .order_by(User.created_at)
            )
        ).scalars()
    )
    demo_mentor = next(m for m in mentors if m.email == "mentor@donish.tj")
    others = [m for m in mentors if m is not demo_mentor] or [demo_mentor]
    owners = [demo_mentor, demo_mentor, others[0], others[min(1, len(others) - 1)]]

    created, groups = 0, []
    for (name, schedule, fmt, room), mentor in zip(GROUPS, owners, strict=True):
        group = (
            await db.execute(select(Group).where(Group.branch_id == branch.id, Group.name == name))
        ).scalar_one_or_none()
        if group is None:
            group = Group(
                branch_id=branch.id,
                track_id=track.id,
                mentor_id=mentor.id,
                name=name,
                schedule=schedule,
                format=fmt,
                room=room,
                capacity=16,
                start_date=(datetime.now(UTC) - timedelta(days=60)).date(),
                ai_mentor=name == "FS-01",  # в FS-01 AI-ментор включён
                ai_hints_only=True,
            )
            db.add(group)
            await db.flush()
            created += 1
        groups.append(group)

    students = list(
        (
            await db.execute(
                select(User)
                .where(User.branch_id == branch.id, User.role == "student", User.group_id.is_(None))
                .order_by(User.created_at)
            )
        ).scalars()
    )
    for i, student in enumerate(students):
        student.group_id = groups[0].id if student.email == "student@donish.tj" else groups[i % 4].id
    await db.flush()
    await seed_live(db, groups[0], track)
    return created


async def seed_live(db, group: Group, track: Track) -> None:
    """Онлайн-уроки FS-01: 4 прошедших с записью и 2 ближайших (14:00 по Душанбе = 09:00 UTC)."""
    if (await db.execute(select(LiveSession.id).where(LiveSession.group_id == group.id))).first():
        return
    first_module = (
        await db.execute(
            select(CourseModule).where(CourseModule.track_id == track.id).order_by(CourseModule.position)
        )
    ).scalars().first()
    today = datetime.now(UTC).replace(hour=9, minute=0, second=0, microsecond=0)
    days = [-9, -7, -4, -2, 1, 3]  # минус — уже прошли
    for lesson, shift in zip(first_module.lessons, days, strict=False):
        db.add(
            LiveSession(
                group_id=group.id,
                lesson_id=lesson.id,
                starts_at=today + timedelta(days=shift),
                duration_minutes=120,
                join_url="https://meet.google.com/abc-defg-hij",
                provider="google_meet",
                recording_url="https://www.youtube.com/watch?v=UB1O30fR-EE" if shift < 0 else None,
                is_cancelled=False,
            )
        )
    await db.flush()


async def ensure_partner_profiles(db) -> int:
    """Партнёр = пользователь (вход) + профиль партнёра (кабинет). Без профиля кабинет отвечает 403.
    Создаём недостающие профили. Существующие не трогаем. Возвращает, сколько создано."""
    have = set((await db.execute(select(Partner.user_id))).scalars())
    users = (await db.execute(select(User).where(User.role == "partner"))).scalars()
    created = 0
    for user in users:
        if user.id in have:
            continue
        code = (user.email or str(user.id)).split("@")[0].replace(".", "-")[:26]
        while await db.scalar(select(Partner.id).where(Partner.code == code)):
            code = f"{code[:24]}-{created + 2}"
        db.add(Partner(user_id=user.id, code=code, specialty="UX/UI дизайн", bio="",
                       share_percent=30, is_active=True, clicks=0))
        await db.flush()
        created += 1
    return created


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

        # --- профиль партнёра для демо-партнёров (без него кабинет партнёра не открывается) ---
        created["partners"] = await ensure_partner_profiles(db)

        # --- курсы, модули и уроки ---
        created["tracks"] = await seed_learning(db, branches["Душанбе"].id)

        # --- группы Душанбе ---
        created["groups"] = await seed_groups(db, branches["Душанбе"])

        await db.commit()
    await engine.dispose()
    print(
        f"Готово: филиалов создано {created['branches']}, людей создано {created['users']}, "
        f"курсов создано {created['tracks']}, групп создано {created['groups']}. "
        f"Пароль у всех — {PASSWORD}"
    )


if __name__ == "__main__":
    asyncio.run(main())
