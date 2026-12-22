"""Все ошибки превращаются в один вид: { data: null, error: { code, message, fields }, meta: null }."""

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.request_context import client_ip
from app.core.responses import ApiError

log = logging.getLogger("app")

# HTTP-статус → код ошибки (если код не указан явно)
STATUS_CODES = {
    400: "BAD_REQUEST",
    401: "UNAUTHORIZED",
    403: "FORBIDDEN",
    404: "ENTITY_NOT_FOUND",
    405: "METHOD_NOT_ALLOWED",
    409: "CONFLICT",
    422: "VALIDATION_ERROR",
    429: "TOO_MANY_REQUESTS",
}


def error_response(
    status: int, code: str, message: str, fields: dict[str, str] | None = None
) -> JSONResponse:
    error: dict = {"code": code, "message": message}
    if fields:
        error["fields"] = fields
    return JSONResponse(status_code=status, content={"data": None, "error": error, "meta": None})


def _field_name(loc: tuple) -> str:
    # ("body", "password") → "password"; ("query", "pageSize") → "pageSize"
    parts = [str(p) for p in loc if p not in ("body", "query", "path", "header", "cookie")]
    return ".".join(parts) or "request"


def _log_forbidden(request: Request, status: int, code: str) -> None:
    """403 — след возможной попытки залезть не туда. Пишем метод, адрес (без ?query) и IP."""
    if status == 403:
        log.warning("403 %s %s: %s (ip=%s)", request.method, request.url.path, code, client_ip.get())


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def api_error(request: Request, exc: ApiError) -> JSONResponse:
        _log_forbidden(request, exc.status, exc.code)
        return error_response(exc.status, exc.code, exc.message, exc.fields)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        fields: dict[str, str] = {}
        for err in exc.errors():
            name = _field_name(tuple(err.get("loc", ())))
            msg = str(err.get("msg", "Неверное значение")).removeprefix("Value error, ")
            fields.setdefault(name, msg)
        return error_response(422, "VALIDATION_ERROR", "Проверьте поля формы", fields)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = STATUS_CODES.get(exc.status_code, "ERROR")
        _log_forbidden(request, exc.status_code, code)
        message = exc.detail if isinstance(exc.detail, str) else code
        return error_response(exc.status_code, code, message)

    @app.exception_handler(Exception)
    async def unexpected_error(_: Request, exc: Exception) -> JSONResponse:
        # подробности — только в логах сервера, наружу — общий текст
        log.exception("Необработанная ошибка: %s", exc)
        return error_response(500, "INTERNAL_ERROR", "Ошибка сервера, попробуйте позже")
