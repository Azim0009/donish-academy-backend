"""Точка входа бэкенда Donish Academy.

Запуск для разработки:  uvicorn app.main:app --reload
Документация API:      http://localhost:8000/docs
"""

import asyncio
from contextlib import asynccontextmanager, suppress

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.core import storage
from app.core.config import settings
from app.core.sections import SectionGuard
from app.core.database import engine
from app.core.errors import register_error_handlers
from app.core.health import router as health_router
from app.core.request_context import RequestContextMiddleware
from app.core.redis import redis
from app.modules.audit.router import router as audit_router
from app.modules.auth.router import router as auth_router
from app.modules.branches.router import router as branches_router
from app.modules.groups.router import director_router as director_groups_router
from app.modules.groups.router import mentor_router as mentor_groups_router
from app.modules.groups.router import student_router as groups_student_router
from app.modules.learning.router import director_router as director_learning_router
from app.modules.learning.router import mentor_router as mentor_learning_router
from app.modules.live.router import mentor_router as mentor_live_router
from app.modules.live.router import student_router as live_student_router
from app.modules.requests.router import super_router as super_requests_router
from app.modules.assessment.router import mentor_router as mentor_assessment_router
from app.modules.assessment.router import student_router as assessment_student_router
from app.modules.payments.router import admin_router, files_router
from app.modules.leads.router import router as leads_router
from app.modules.notifications.router import router as notifications_router
from app.modules.tasks.router import router as tasks_router
from app.modules.accounting.router import accountant_router
from app.modules.accounting.router import director_router as director_accounting_router
from app.modules.analytics.router import router as analytics_router
from app.modules.reports.router import director_router as director_reports_router
from app.modules.reports.router import super_router as super_reports_router
from app.modules.contracts.router import director_router as director_contracts_router
from app.modules.contracts.router import super_router as super_contracts_router
from app.modules.ai.router import router as ai_router
from app.modules.partners.router import partner_router
from app.modules.reminders.service import reminders_loop
from app.modules.partners.router import super_router as super_partners_router
from app.modules.partners.router import review_router as partner_review_router
from app.modules.learning.router import student_router as learning_router
from app.modules.learning.router import super_router as super_learning_router
from app.modules.users.manage_router import director_router as director_users_router
from app.modules.users.manage_router import super_router as super_users_router
from app.modules.users.router import router as users_router


@asynccontextmanager
async def lifespan(_: FastAPI):
    # фоновая задача: раз в минуту отправляет напоминания (в тестах выключена)
    task = None
    if settings.reminders_enabled and settings.app_env != "test":
        task = asyncio.create_task(reminders_loop())
    yield
    if task:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
    # при остановке сервера аккуратно закрываем соединения
    await redis.aclose()
    await engine.dispose()


# страницы /docs, /redoc и файл /openapi.json — только для разработки и тестов:
# на сервере они показали бы посторонним список всех эндпоинтов
docs_on = settings.app_env in ("dev", "test")
app = FastAPI(
    title=settings.app_name,
    version="0.9.1",
    lifespan=lifespan,
    docs_url="/docs" if docs_on else None,
    redoc_url="/redoc" if docs_on else None,
    openapi_url="/openapi.json" if docs_on else None,
)

# CORS: фронтенд с этих адресов может обращаться к API (с cookie)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# IP клиента — для журнала аудита
app.add_middleware(RequestContextMiddleware)

# все ошибки — в формате { data: null, error: {...}, meta: null }
register_error_handlers(app)

app.include_router(health_router)

# Все модули подключаются сюда с префиксом /api/v1 (как VITE_API_URL во фронтенде)
api = APIRouter(prefix="/api/v1")
api.include_router(auth_router)
api.include_router(users_router)
api.include_router(branches_router)
api.include_router(director_users_router, dependencies=[SectionGuard])
api.include_router(super_users_router)
api.include_router(audit_router)
api.include_router(director_learning_router, dependencies=[SectionGuard])
api.include_router(learning_router)
api.include_router(super_learning_router)
api.include_router(director_groups_router, dependencies=[SectionGuard])
api.include_router(mentor_groups_router, dependencies=[SectionGuard])
api.include_router(groups_student_router)
api.include_router(mentor_live_router, dependencies=[SectionGuard])
api.include_router(live_student_router)
api.include_router(mentor_learning_router, dependencies=[SectionGuard])
api.include_router(super_requests_router)
api.include_router(mentor_assessment_router, dependencies=[SectionGuard])
api.include_router(assessment_student_router)
api.include_router(admin_router, dependencies=[SectionGuard])
api.include_router(files_router)
api.include_router(notifications_router)
api.include_router(tasks_router, dependencies=[SectionGuard])
api.include_router(leads_router, dependencies=[SectionGuard])
api.include_router(accountant_router, dependencies=[SectionGuard])
api.include_router(director_accounting_router, dependencies=[SectionGuard])
api.include_router(analytics_router, dependencies=[SectionGuard])
api.include_router(director_reports_router, dependencies=[SectionGuard])
api.include_router(super_reports_router)
api.include_router(director_contracts_router, dependencies=[SectionGuard])
api.include_router(super_contracts_router)
api.include_router(ai_router)
api.include_router(partner_router, dependencies=[SectionGuard])
api.include_router(super_partners_router)
api.include_router(partner_review_router, dependencies=[SectionGuard])
app.include_router(api)

# открытые файлы (фото филиала). Паспорта лежат в private/ и сюда не попадают
(storage.root() / "public").mkdir(parents=True, exist_ok=True)
app.mount(storage.PUBLIC_URL, StaticFiles(directory=storage.root() / "public"), name="files")
