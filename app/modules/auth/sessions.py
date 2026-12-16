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


# ---------- Лимит попыток входа (ступеньки) ----------
# Всё по одному человеку хранится под его ключом (keys.login_key):
#   login_fail:{key}     — ошибок в текущей ступеньке (0..2)
#   login_strikes:{key}  — сколько блоков уже было (0, 1, 2)
#   login_lock:{key}     — сам блок; Redis удалит его сам через 10 минут или 1 день
# И отдельно по компьютеру:
#   login_fail_ip:{ip}   — ошибок с этого IP по любым логинам за окно
DAY = 86400


def _fail(key: str) -> str:
    return f"login_fail:{key}"


def _strikes(key: str) -> str:
    return f"login_strikes:{key}"


def _lock(key: str) -> str:
    return f"login_lock:{key}"


def _ip(ip: str) -> str:
    return f"login_fail_ip:{ip}"


async def lock_seconds(key: str) -> int:
    """Сколько секунд ещё действует блок входа (0 — блока нет)."""
    ttl = await redis.ttl(_lock(key))
    return max(ttl, 0)


async def ip_blocked(ip: str) -> bool:
    if not ip:
        return False
    value = await redis.get(_ip(ip))
    return value is not None and int(value) >= settings.login_ip_max_attempts


async def register_fail(key: str, ip: str = "") -> int:
    """Неверный пароль. Если это была последняя попытка ступеньки — ставим блок.
    Возвращает длину нового блока в секундах (0 — блока пока нет)."""
    if ip:
        count = await redis.incr(_ip(ip))
        if count == 1:
            await redis.expire(_ip(ip), settings.login_ip_window_minutes * 60)

    fails = await redis.incr(_fail(key))
    await redis.expire(_fail(key), DAY)
    if fails < settings.login_step_attempts:
        return 0

    # ступенька закончилась: обнуляем ошибки и ставим блок
    await redis.delete(_fail(key))
    strikes = await redis.incr(_strikes(key))
    await redis.expire(_strikes(key), DAY)
    if strikes >= settings.login_steps:
        seconds = settings.login_long_lock_hours * 3600
        await redis.delete(_strikes(key))  # после суточного блока — всё с начала
    else:
        seconds = settings.login_short_lock_minutes * 60
    await redis.set(_lock(key), "1", ex=seconds)
    return seconds


async def clear_fails(key: str) -> None:
    """Правильный вход, новый пароль или «Снять блок» — всё с нуля.
    Счётчик IP не трогаем: иначе можно войти в свой аккаунт и снова перебирать чужие."""
    await redis.delete(_fail(key), _strikes(key), _lock(key))


async def locked_until_map(keys: list[str]) -> dict[str, int]:
    """{ключ: секунд до конца блока} — только для тех, у кого блок есть. Для списков."""
    if not keys:
        return {}
    pipe = redis.pipeline()
    for k in keys:
        pipe.ttl(_lock(k))
    ttls = await pipe.execute()
    return {k: t for k, t in zip(keys, ttls, strict=True) if t and t > 0}


# ---------- Восстановление пароля ----------
async def save_reset_token(token: str, user_id: uuid.UUID) -> None:
    await redis.set(f"pwreset:{token}", str(user_id), ex=PASSWORD_RESET_SECONDS)


async def pop_reset_token(token: str) -> str | None:
    """Ссылка одноразовая: получили — сразу удалили."""
    return await redis.getdel(f"pwreset:{token}")
