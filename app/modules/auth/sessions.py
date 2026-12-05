"""Хранение состояния входа в Redis.

- revoked:{jti}        — отозванный токен (после выхода), живёт до конца срока токена
- valid_after:{user}   — токены, выданные раньше этого момента, не работают
                         (после смены пароля — выход со всех устройств)
- login_fail:{login}   — счётчик неверных паролей
- pwreset:{token}      — ссылка «восстановить пароль», живёт 1 час
"""

import time
import uuid

from app.core.config import settings
from app.core.redis import redis

PASSWORD_RESET_SECONDS = 3600


async def revoke(jti: str | None, exp: float | None) -> None:
    if not jti or not exp:
        return
    ttl = int(exp - time.time())
    if ttl > 0:
        await redis.set(f"revoked:{jti}", "1", ex=ttl)


async def is_revoked(jti: str | None) -> bool:
    return bool(jti) and await redis.exists(f"revoked:{jti}") == 1


async def end_all_sessions(user_id: uuid.UUID) -> None:
    """Все токены, выданные до этой секунды, перестают работать."""
    ttl = settings.refresh_token_days * 86400
    await redis.set(f"valid_after:{user_id}", str(time.time()), ex=ttl)


async def issued_before_reset(user_id: str, iat: float | None) -> bool:
    value = await redis.get(f"valid_after:{user_id}")
    return value is not None and (iat or 0) < float(value)


# ---------- Лимит попыток входа ----------
def _fail_key(login: str) -> str:
    return f"login_fail:{login}"


async def too_many_attempts(login: str) -> bool:
    count = await redis.get(_fail_key(login))
    return count is not None and int(count) >= settings.login_max_attempts


async def register_fail(login: str) -> None:
    key = _fail_key(login)
    count = await redis.incr(key)
    if count == 1:
        await redis.expire(key, settings.login_block_minutes * 60)


async def clear_fails(login: str) -> None:
    await redis.delete(_fail_key(login))


# ---------- Восстановление пароля ----------
async def save_reset_token(token: str, user_id: uuid.UUID) -> None:
    await redis.set(f"pwreset:{token}", str(user_id), ex=PASSWORD_RESET_SECONDS)


async def pop_reset_token(token: str) -> str | None:
    """Ссылка одноразовая: получили — сразу удалили."""
    return await redis.getdel(f"pwreset:{token}")
