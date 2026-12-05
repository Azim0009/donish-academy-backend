"""Точка входа бэкенда Donish Academy.

Запуск для разработки:  uvicorn app.main:app --reload
Документация API:      http://localhost:8000/docs
"""

from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.core.database import engine
from app.core.health import router as health_router
from app.core.redis import redis


@asynccontextmanager
async def lifespan(_: FastAPI):
    yield
    # при остановке сервера аккуратно закрываем соединения
    await redis.aclose()
    await engine.dispose()


app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)

# CORS: фронтенд с этих адресов может обращаться к API (с cookie)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health_router)

# Все модули подключаются сюда с префиксом /api/v1 (как VITE_API_URL во фронтенде)
api = APIRouter(prefix="/api/v1")
app.include_router(api)
