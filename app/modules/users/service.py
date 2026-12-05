"""Правила для своего профиля: смена имени, почты (= логина) и пароля."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.responses import ApiError
from app.core.security import hash_password, verify_password
from app.modules.auth import sessions
from app.modules.users import repository as users_repo
from app.modules.users.models import User
from app.modules.users.schemas import PasswordChange, ProfileUpdate


async def update_profile(db: AsyncSession, user: User, data: ProfileUpdate) -> User:
    if data.email is not None and data.email.lower() != (user.email or "").lower():
        # почта сотрудника — это его логин: менять только с текущим паролем
        if not data.current_password or not verify_password(
            data.current_password, user.password_hash
        ):
            raise ApiError(
                422,
                "VALIDATION_ERROR",
                "Чтобы сменить почту, введите текущий пароль",
                {"currentPassword": "Неверный пароль"},
            )
        other = await users_repo.get_by_email(db, data.email)
        if other is not None and other.id != user.id:
            raise ApiError(409, "EMAIL_ALREADY_EXISTS", "Этот email уже занят")
        user.email = data.email.lower()
    if data.name is not None:
        user.name = data.name.strip()
    if data.language is not None:
        user.language = data.language
    if data.theme is not None:
        user.theme = data.theme
    await db.commit()
    await db.refresh(user)
    return user


async def change_password(db: AsyncSession, user: User, data: PasswordChange) -> None:
    if not verify_password(data.current, user.password_hash):
        raise ApiError(
            422, "VALIDATION_ERROR", "Неверный текущий пароль", {"current": "Неверный пароль"}
        )
    user.password_hash = hash_password(data.password)
    await db.commit()
    # выход со всех устройств: старые токены больше не работают
    await sessions.end_all_sessions(user.id)
