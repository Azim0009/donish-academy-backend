"""Отчёты директора филиала.

/director/reports            — директор: список, создать, изменить, обновить цифры, отправить
/superadmin/reports          — SuperAdmin: присланные отчёты, кто не прислал, принять / вернуть
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.core.deps import DB, require_role
from app.core.responses import ApiError, Envelope, ok
from app.modules.reports import service as s
from app.modules.reports.schemas import (
    DecisionIn,
    MissingBranch,
    PeriodIn,
    ReportOut,
    ReportUpdateIn,
    ReportWithPrevious,
    SuperReports,
)
from app.modules.users.models import User

Director = Annotated[User, Depends(require_role("director"))]
SuperAdmin = Annotated[User, Depends(require_role("super_admin"))]

director_router = APIRouter(prefix="/director/reports", tags=["director: отчёты"])
super_router = APIRouter(prefix="/superadmin/reports", tags=["superadmin: отчёты"])


def with_branch(user: User) -> User:
    if user.branch is None:
        raise ApiError(403, "FORBIDDEN", "Вы не привязаны к филиалу")
    return user


@director_router.get("", response_model=Envelope[list[ReportOut]])
async def reports(me: Director, db: DB):
    return ok([ReportOut.model_validate(r) for r in await s.director_list(db, with_branch(me).branch_id)])


@director_router.post("", response_model=Envelope[ReportOut], status_code=status.HTTP_201_CREATED)
async def create(data: PeriodIn, me: Director, db: DB):
    return ok(ReportOut.model_validate(await s.create(db, with_branch(me), data.date_from, data.date_to)))


@director_router.get("/{report_id}", response_model=Envelope[ReportOut])
async def one(report_id: uuid.UUID, me: Director, db: DB):
    return ok(ReportOut.model_validate(await s.own(db, me, report_id)))


@director_router.put("/{report_id}", response_model=Envelope[ReportOut])
async def update(report_id: uuid.UUID, data: ReportUpdateIn, me: Director, db: DB):
    return ok(ReportOut.model_validate(await s.update(db, me, report_id, data)))


@director_router.post("/{report_id}/refresh", response_model=Envelope[ReportOut])
async def refresh(report_id: uuid.UUID, me: Director, db: DB):
    return ok(ReportOut.model_validate(await s.refresh(db, with_branch(me), report_id)))


@director_router.post("/{report_id}/send", response_model=Envelope[ReportOut])
async def send(report_id: uuid.UUID, me: Director, db: DB):
    return ok(ReportOut.model_validate(await s.send(db, with_branch(me), report_id)))


@super_router.get("", response_model=Envelope[SuperReports])
async def super_reports(
    _: SuperAdmin, db: DB,
    month: str | None = Query(None, max_length=7),
    status: str | None = Query(None, max_length=10),
):
    reports, missing, months = await s.super_list(db, month, status)
    return ok(
        SuperReports(
            reports=[ReportOut.model_validate(r) for r in reports],
            missing=[MissingBranch(**m) for m in missing],
            months=months,
        )
    )


@super_router.get("/{report_id}", response_model=Envelope[ReportWithPrevious])
async def super_report(report_id: uuid.UUID, _: SuperAdmin, db: DB):
    r, prev = await s.super_get(db, report_id)
    return ok(ReportWithPrevious(report=ReportOut.model_validate(r), previous=ReportOut.model_validate(prev) if prev else None))


@super_router.post("/{report_id}/review", response_model=Envelope[ReportOut])
async def review(report_id: uuid.UUID, data: DecisionIn, admin: SuperAdmin, db: DB):
    return ok(ReportOut.model_validate(await s.decide(db, admin, report_id, data.decision, data.comment)))
