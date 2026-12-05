"""Единый ответ API: { data, error, meta } — как ждёт фронтенд (core/api/types.ts)."""

from typing import Any, Generic, TypeVar

from fastapi import Query
from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel

T = TypeVar("T")


class CamelModel(BaseModel):
    """База для схем: в Python snake_case, в JSON — camelCase (branch_id → branchId)."""

    model_config = ConfigDict(
        alias_generator=to_camel, populate_by_name=True, from_attributes=True
    )


class ErrorBody(CamelModel):
    code: str
    message: str
    fields: dict[str, str] | None = None


class PageMeta(CamelModel):
    page: int
    page_size: int
    total: int


class Envelope(CamelModel, Generic[T]):
    data: T | None = None
    error: ErrorBody | None = None
    meta: PageMeta | None = None


def ok(data: Any = None, meta: PageMeta | None = None) -> dict:
    """Успешный ответ. В роутере: return ok(user)."""
    return {"data": data, "error": None, "meta": meta}


class ApiError(Exception):
    """Ошибка с кодом из контракта. В service: raise ApiError(404, "ENTITY_NOT_FOUND", "...")."""

    def __init__(
        self, status: int, code: str, message: str, fields: dict[str, str] | None = None
    ) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.fields = fields


class PageParams:
    """Параметры списка: ?page=1&pageSize=20&search=...&sortBy=...&sortDirection=asc"""

    def __init__(
        self,
        page: int = Query(1, ge=1),
        page_size: int = Query(20, ge=1, le=100, alias="pageSize"),
        search: str | None = Query(None, max_length=100),
        sort_by: str | None = Query(None, alias="sortBy"),
        sort_direction: str = Query("asc", alias="sortDirection", pattern="^(asc|desc)$"),
    ) -> None:
        self.page = page
        self.page_size = page_size
        self.search = search.strip() if search else None
        self.sort_by = sort_by
        self.sort_direction = sort_direction

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.page_size

    def meta(self, total: int) -> PageMeta:
        return PageMeta(page=self.page, page_size=self.page_size, total=total)
