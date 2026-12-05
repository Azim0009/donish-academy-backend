"""Зависимости FastAPI (Depends): текущий пользователь, роли, филиал.

В роутере:
    user: CurrentUser                                  — любой вошедший
    user: User = Depends(require_role("director"))     — только директор
    ensure_branch(user, branch_id)                     — только свой филиал
"""

import uuid
from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.responses import ApiError
from app.core.security import decode_token
from app.modules.auth import sessions
from app.modules.users import repository as users_repo
from app.modules.users.models import User

DB = Annotated[AsyncSession, Depends(get_db)]

# auto_error=False — сами отвечаем в формате { data, error, meta }
bearer = HTTPBearer(auto_error=False)

def unauthorized() -> ApiError:
    return ApiError(401, "UNAUTHORIZED", "Войдите в систему")


async def get_current_user(
    db: DB,
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> User:
    if creds is None:
        raise unauthorized()
    payload = decode_token(creds.credentials, "access")
    if payload is None:
        raise ApiError(401, "UNAUTHORIZED", "Сессия истекла, войдите снова")
    if await sessions.is_revoked(payload.get("jti")):
        raise unauthorized()
    if await sessions.issued_before_reset(payload["sub"], payload.get("iat")):
        raise unauthorized()
    try:
        user_id = uuid.UUID(payload["sub"])
    except ValueError:
        raise unauthorized() from None
    user = await users_repo.get_by_id(db, user_id)
    if user is None:
        raise unauthorized()
    if user.is_blocked:
        raise ApiError(403, "ACCOUNT_BLOCKED", "Аккаунт заблокирован. Обратитесь к администратору")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_role(*roles: str):
    """Пускает, если у пользователя есть хотя бы одна из ролей (учитывая мульти-роль)."""

    async def checker(user: CurrentUser) -> User:
        if not set(user.all_roles) & set(roles):
            raise ApiError(403, "FORBIDDEN", "Нет доступа к этому разделу")
        return user

    return checker


def ensure_branch(user: User, branch_id: uuid.UUID | None) -> None:
    """Данные чужого филиала нельзя. SuperAdmin видит все филиалы."""
    if user.role == "super_admin":
        return
    if branch_id is None or user.branch_id != branch_id:
        raise ApiError(403, "BRANCH_ACCESS_DENIED", "Нет доступа к данным этого филиала")
