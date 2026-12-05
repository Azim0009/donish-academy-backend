"""Первые тесты: приложение запускается, документация открывается."""

from httpx import ASGITransport, AsyncClient

from app.main import app


async def test_docs_open() -> None:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.get("/docs")
    assert res.status_code == 200


async def test_openapi_has_health() -> None:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.get("/openapi.json")
    assert "/health" in res.json()["paths"]
