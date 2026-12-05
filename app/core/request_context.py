"""Данные текущего запроса, доступные в любом месте кода (через ContextVar).

Middleware в main.py кладёт сюда IP-адрес. Журнал аудита берёт его отсюда,
поэтому не нужно передавать request через все функции.
"""

from contextvars import ContextVar

client_ip: ContextVar[str] = ContextVar("client_ip", default="")


class RequestContextMiddleware:
    """Перед каждым запросом запоминает IP клиента.

    На сервере за nginx настоящий IP приходит в заголовке X-Forwarded-For —
    там uvicorn запускают с --proxy-headers, и он сам подставит правильный адрес.
    """

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] == "http":
            client = scope.get("client")
            client_ip.set(client[0] if client else "")
        await self.app(scope, receive, send)
