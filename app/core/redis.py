"""Подключение к Redis (кэш, лимиты попыток, очередь задач)."""

from redis.asyncio import Redis

from app.core.config import settings

redis = Redis.from_url(settings.redis_url, decode_responses=True)
