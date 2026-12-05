"""Пароли (bcrypt) и токены (JWT).

access-токен — 15 минут, идёт в заголовке Authorization: Bearer ...
refresh-токен — 30 дней, лежит в httpOnly-cookie, нужен только для /auth/refresh.
"""

import uuid
from datetime import UTC, datetime, timedelta

import bcrypt
import jwt

from app.core.config import settings

ALGORITHM = "HS256"


# ---------- Пароли ----------
def hash_password(password: str) -> str:
    # bcrypt специально медленный и добавляет «соль» — перебор паролей очень дорогой
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode(), password_hash.encode())
    except ValueError:  # испорченный хеш в базе
        return False


# ---------- Токены ----------
def _encode(payload: dict, lifetime: timedelta) -> str:
    now = datetime.now(UTC)
    # iat с долями секунды — чтобы точно отличать токены до и после смены пароля
    payload = {**payload, "iat": now.timestamp(), "exp": now + lifetime}
    return jwt.encode(payload, settings.jwt_secret, algorithm=ALGORITHM)


def create_access_token(user_id: uuid.UUID) -> str:
    # jti — номер токена: при выходе токен отзывается в Redis
    return _encode(
        {"sub": str(user_id), "type": "access", "jti": uuid.uuid4().hex},
        timedelta(minutes=settings.access_token_minutes),
    )


def create_refresh_token(user_id: uuid.UUID) -> tuple[str, str]:
    """Возвращает (токен, jti). jti — номер токена, по нему токен отзывают в Redis."""
    jti = uuid.uuid4().hex
    token = _encode(
        {"sub": str(user_id), "type": "refresh", "jti": jti},
        timedelta(days=settings.refresh_token_days),
    )
    return token, jti


def decode_token(token: str, expected_type: str) -> dict | None:
    """Проверяет подпись, срок и тип. Если что-то не так — None."""
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=[ALGORITHM])
    except jwt.PyJWTError:
        return None
    if payload.get("type") != expected_type or "sub" not in payload:
        return None
    return payload
