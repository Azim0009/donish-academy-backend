"""Адреса входа: /api/v1/auth/*"""

from typing import Annotated

from fastapi import APIRouter, Cookie, Depends, Response
from fastapi.security import HTTPAuthorizationCredentials

from app.core.config import settings
from app.core.deps import DB, bearer
from app.core.security import decode_token
from app.core.responses import Envelope, ok
from app.modules.auth import service
from app.modules.auth.schemas import (
    AccessTokenOut,
    AuthResult,
    ForgotPasswordIn,
    LoginIn,
    RegisterIn,
    ResetPasswordIn,
)
from app.modules.users.schemas import to_user_out

router = APIRouter(prefix="/auth", tags=["auth"])

REFRESH_COOKIE = "refresh_token"
# cookie уходит только на адреса /api/v1/auth — остальным запросам она не нужна
COOKIE_PATH = "/api/v1/auth"

RefreshCookie = Annotated[str | None, Cookie(alias=REFRESH_COOKIE)]


def set_refresh_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        REFRESH_COOKIE,
        token,
        max_age=settings.refresh_token_days * 86400,
        httponly=True,  # JavaScript не видит — XSS не украдёт
        secure=settings.cookie_secure,  # на сервере — только по HTTPS
        samesite="lax",
        path=COOKIE_PATH,
        domain=settings.cookie_domain,
    )


def clear_refresh_cookie(response: Response) -> None:
    response.delete_cookie(REFRESH_COOKIE, path=COOKIE_PATH, domain=settings.cookie_domain)


@router.post("/login", response_model=Envelope[AuthResult])
async def login(data: LoginIn, response: Response, db: DB):
    user, access, refresh = await service.login(db, data)
    set_refresh_cookie(response, refresh)
    return ok(AuthResult(user=to_user_out(user), access_token=access))


@router.post("/register", response_model=Envelope[AuthResult], status_code=201)
async def register(data: RegisterIn, response: Response, db: DB):
    user, access, refresh = await service.register(db, data)
    set_refresh_cookie(response, refresh)
    return ok(AuthResult(user=to_user_out(user), access_token=access))


@router.post("/refresh", response_model=Envelope[AccessTokenOut])
async def refresh(response: Response, db: DB, refresh_token: RefreshCookie = None):
    access, new_refresh = await service.refresh(db, refresh_token)
    set_refresh_cookie(response, new_refresh)
    return ok(AccessTokenOut(access_token=access))


@router.post("/logout", response_model=Envelope[None])
async def logout(
    response: Response,
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    refresh_token: RefreshCookie = None,
):
    """Выход работает, даже если access-токен уже истёк: отзываем всё, что прислали."""
    access_payload = decode_token(creds.credentials, "access") if creds else None
    await service.logout(refresh_token, access_payload)
    clear_refresh_cookie(response)
    return ok(None)


@router.post("/forgot-password", response_model=Envelope[None])
async def forgot_password(data: ForgotPasswordIn, db: DB):
    await service.forgot_password(db, data.email)
    return ok(None)


@router.post("/reset-password", response_model=Envelope[None])
async def reset_password(data: ResetPasswordIn, db: DB):
    await service.reset_password(db, data.token, data.password)
    return ok(None)
