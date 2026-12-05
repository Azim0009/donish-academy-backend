"""Правила входа: проверка пароля, лимит попыток, токены, восстановление пароля."""

import logging
import re
import secrets
import uuid
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.responses import ApiError
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)
from app.modules.audit import service as audit
from app.modules.auth import sessions
from app.modules.auth.schemas import LoginIn, RegisterIn
from app.modules.users import repository as users_repo
from app.modules.users.models import User

log = logging.getLogger("app.auth")


def _bad_login() -> ApiError:
    # одинаковый текст — чтобы нельзя было узнать, есть ли такой логин
    return ApiError(401, "UNAUTHORIZED", "Неверный логин или пароль")


def issue_tokens(user: User) -> tuple[str, str]:
    """(access, refresh) для пользователя."""
    refresh, _ = create_refresh_token(user.id)
    return create_access_token(user.id), refresh


async def find_user_by_login(db: AsyncSession, raw: str) -> User | None:
    """Ученик — по телефону, сотрудник — по логину или почте."""
    is_phone = not re.search(r"[a-zа-я@]", raw, re.IGNORECASE)
    if is_phone:
        digits = re.sub(r"\D", "", raw)
        if len(digits) < 9:
            return None
        return await users_repo.get_student_by_phone(db, digits[-9:])
    email = raw if "@" in raw else f"{raw}@{settings.staff_email_domain}"
    return await users_repo.get_by_email(db, email)


async def login(db: AsyncSession, data: LoginIn) -> tuple[User, str, str]:
    raw = data.login.strip().lower()
    if await sessions.too_many_attempts(raw):
        raise ApiError(
            429,
            "TOO_MANY_REQUESTS",
            f"Слишком много попыток. Попробуйте через {settings.login_block_minutes} минут",
        )
    user = await find_user_by_login(db, raw)
    if user is None or not verify_password(data.password, user.password_hash):
        await sessions.register_fail(raw)
        raise _bad_login()
    if user.is_blocked:
        raise ApiError(403, "ACCOUNT_BLOCKED", "Аккаунт заблокирован. Обратитесь к администратору")
    await sessions.clear_fails(raw)
    # «был в сети» — для списков сотрудников
    user.last_active_at = datetime.now(UTC)
    # входы сотрудников — в журнал (входы учеников не пишем: их очень много)
    if user.role != "student":
        audit.record(
            db, user, "Login", "User", "Вход в систему", branch=user.branch, entity_id=user.id
        )
    await db.commit()
    access, refresh = issue_tokens(user)
    return user, access, refresh


async def register(db: AsyncSession, data: RegisterIn) -> tuple[User, str, str]:
    """Самостоятельная регистрация — это ученик без филиала (филиал назначит администратор)."""
    if await users_repo.get_by_email(db, data.email):
        raise ApiError(409, "EMAIL_ALREADY_EXISTS", "Этот email уже зарегистрирован")
    user = User(
        email=data.email.lower(),
        name=data.name.strip(),
        password_hash=hash_password(data.password),
        role="student",
        language="ru",
        theme="light",
        xp=0,
        is_blocked=False,
        denied_sections=[],
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    access, refresh = issue_tokens(user)
    return user, access, refresh


async def refresh(db: AsyncSession, refresh_token: str | None) -> tuple[str, str]:
    """Новый access-токен по refresh-cookie. Старый refresh отзываем (ротация)."""
    payload = decode_token(refresh_token, "refresh") if refresh_token else None
    if payload is None or await sessions.is_revoked(payload.get("jti")):
        raise ApiError(401, "UNAUTHORIZED", "Сессия истекла, войдите снова")
    if await sessions.issued_before_reset(payload["sub"], payload.get("iat")):
        raise ApiError(401, "UNAUTHORIZED", "Сессия истекла, войдите снова")
    user = await users_repo.get_by_id(db, uuid.UUID(payload["sub"]))
    if user is None:
        raise ApiError(401, "UNAUTHORIZED", "Сессия истекла, войдите снова")
    if user.is_blocked:
        raise ApiError(403, "ACCOUNT_BLOCKED", "Аккаунт заблокирован. Обратитесь к администратору")
    await sessions.revoke(payload.get("jti"), payload.get("exp"))
    return issue_tokens(user)


async def logout(refresh_token: str | None, access_payload: dict | None) -> None:
    """Отзываем и refresh из cookie, и текущий access — оба больше не работают."""
    if refresh_token:
        payload = decode_token(refresh_token, "refresh")
        if payload:
            await sessions.revoke(payload.get("jti"), payload.get("exp"))
    if access_payload:
        await sessions.revoke(access_payload.get("jti"), access_payload.get("exp"))


async def forgot_password(db: AsyncSession, email: str) -> None:
    """Всегда отвечаем «ок» — чтобы нельзя было проверить, чей email есть в системе."""
    user = await users_repo.get_by_email(db, email)
    if user is None or user.is_blocked:
        return
    token = secrets.token_urlsafe(32)
    await sessions.save_reset_token(token, user.id)
    link = f"{settings.frontend_url}/reset-password/{token}"
    # TODO: отправка письма (этап уведомлений). Пока ссылка — в логах сервера.
    log.warning("Ссылка для восстановления пароля %s: %s", user.email, link)


async def reset_password(db: AsyncSession, token: str, password: str) -> None:
    user_id = await sessions.pop_reset_token(token)
    user = await users_repo.get_by_id(db, uuid.UUID(user_id)) if user_id else None
    if user is None:
        raise ApiError(400, "BAD_REQUEST", "Ссылка устарела. Запросите восстановление ещё раз")
    user.password_hash = hash_password(password)
    await db.commit()
    await sessions.end_all_sessions(user.id)
    await sessions.clear_fails((user.email or "").lower())
