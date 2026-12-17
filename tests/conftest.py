"""Общая подготовка тестов.

Тесты работают с отдельной базой donish_test и Redis-базой №15 —
рабочие данные (база donish) не трогаются. Нужен запущенный docker compose.
"""

import os
import tempfile

# ВАЖНО: до импорта app — настройки читаются при импорте
os.environ["APP_ENV"] = "test"
os.environ["POSTGRES_DB"] = "donish_test"
os.environ["REDIS_URL"] = "redis://localhost:6379/15"
# файлы тестов — во временную папку
os.environ["STORAGE_DIR"] = tempfile.mkdtemp(prefix="donish_test_")

import asyncpg  # noqa: E402
import pytest  # noqa: E402
from fastapi import APIRouter, Depends  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.core.database import SessionLocal, engine  # noqa: E402
from app.core.deps import require_role  # noqa: E402
from app.core.redis import redis  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Base  # noqa: E402
from app.modules.branches.models import Branch  # noqa: E402
from app.modules.users.models import User, UserRole  # noqa: E402

PASSWORD = "password1"

# адреса только для тестов: проверяем роли
test_router = APIRouter(prefix="/api/v1/_test")


@test_router.get("/director-only")
async def director_only(_: User = Depends(require_role("director"))):
    return {"data": "ok", "error": None, "meta": None}


@test_router.get("/mentor-only")
async def mentor_only(_: User = Depends(require_role("mentor"))):
    return {"data": "ok", "error": None, "meta": None}


app.include_router(test_router)


async def _create_test_database() -> None:
    conn = await asyncpg.connect(
        user=settings.postgres_user,
        password=settings.postgres_password,
        host=settings.postgres_host,
        port=settings.postgres_port,
        database="postgres",
    )
    try:
        exists = await conn.fetchval(
            "SELECT 1 FROM pg_database WHERE datname = $1", settings.postgres_db
        )
        if not exists:
            await conn.execute(f'CREATE DATABASE "{settings.postgres_db}"')
    finally:
        await conn.close()


@pytest.fixture(scope="session", autouse=True)
async def database():
    await _create_test_database()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    yield
    await redis.aclose()
    await engine.dispose()


@pytest.fixture(autouse=True)
async def clean(database):
    """Каждый тест начинается с пустых таблиц и пустого Redis."""
    async with engine.begin() as conn:
        await conn.execute(text("TRUNCATE lesson_drafts, module_drafts, reminders_sent, ai_questions, partner_students, partner_lessons, partner_modules, partner_courses, partners, contracts, contract_templates, platform_settings, branch_reports, inventory_checks, inventory_items, accountant_reports, expense_entries, lead_notes, leads, task_comments, tasks, notifications, payments, submissions, week_scores, extra_exams, requests, live_sessions, lesson_progress, groups, lessons, course_modules, tracks, audit_logs, user_roles, users, branches CASCADE"))
    await redis.flushdb()
    yield


@pytest.fixture(scope="session")
async def client():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


@pytest.fixture(autouse=True)
def fresh_cookies(client):
    client.cookies.clear()


async def make_branch(name: str = "Душанбе") -> Branch:
    async with SessionLocal() as db:
        branch = Branch(name=name, address="", phone="", status="active")
        db.add(branch)
        await db.commit()
        await db.refresh(branch)
        return branch


async def make_user(
    email: str | None = "director@donish.tj",
    role: str = "director",
    *,
    extra_roles: tuple[str, ...] = (),
    phone: str | None = None,
    branch: Branch | None = None,
    blocked: bool = False,
) -> User:
    async with SessionLocal() as db:
        user = User(
            email=email,
            phone=phone,
            name="Тест",
            password_hash=hash_password(PASSWORD),
            role=role,
            branch_id=branch.id if branch else None,
            is_blocked=blocked,
            language="ru",
            theme="light",
            xp=0,
            denied_sections=[],
            extra_roles=[UserRole(role=r) for r in extra_roles],
        )
        db.add(user)
        await db.commit()
        await db.refresh(user)
        return user


async def login(client: AsyncClient, login: str, password: str = PASSWORD):
    return await client.post("/api/v1/auth/login", json={"login": login, "password": password})


def bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}
