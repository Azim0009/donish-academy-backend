"""Свой профиль: /api/v1/users/me"""

from fastapi import APIRouter, Response

from app.core.deps import DB, CurrentUser
from app.core.responses import Envelope, ok
from app.modules.auth.router import set_refresh_cookie
from app.modules.auth.schemas import AccessTokenOut
from app.modules.auth.service import issue_tokens
from app.modules.users import service
from app.modules.users.schemas import PasswordChange, ProfileUpdate, UserOut, to_user_out

router = APIRouter(prefix="/users", tags=["users"])


@router.get("/me", response_model=Envelope[UserOut])
async def me(user: CurrentUser):
    return ok(to_user_out(user))


@router.patch("/me", response_model=Envelope[UserOut])
async def update_me(data: ProfileUpdate, user: CurrentUser, db: DB):
    user = await service.update_profile(db, user, data)
    return ok(to_user_out(user))


@router.patch("/me/password", response_model=Envelope[AccessTokenOut])
async def change_password(data: PasswordChange, user: CurrentUser, db: DB, response: Response):
    """После смены пароля все старые входы (на других устройствах) перестают работать.
    Это устройство получает новые токены и остаётся в системе."""
    await service.change_password(db, user, data)
    access, refresh = issue_tokens(user)
    set_refresh_cookie(response, refresh)
    return ok(AccessTokenOut(access_token=access))
