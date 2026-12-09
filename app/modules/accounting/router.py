"""Этап 8: бухгалтер и директор.

/accountant/expenses              — журнал расходов (бухгалтер)
/accountant/employees             — сотрудники филиала для зарплат
/accountant/reports               — отчёты бухгалтера директору
/director/accountant-reports      — директор принимает или возвращает
/accountant/inventory             — имущество филиала и сверки (бухгалтер, директор смотрит)
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, status

from app.core.deps import DB, require_role
from app.core.responses import ApiError, Envelope, ok
from app.modules.accounting import service as s
from app.modules.accounting.schemas import (
    AccountantReportOut,
    CheckIn,
    CommentIn,
    Employee,
    ExpenseIn,
    ExpenseOut,
    InventoryCheckOut,
    InventoryIn,
    InventoryList,
    InventoryOut,
    InventoryPatchIn,
    ReportPeriodIn,
    ReviewIn,
)
from app.modules.branches.models import Branch
from app.modules.users.models import User

Accountant = Annotated[User, Depends(require_role("accountant"))]
Director = Annotated[User, Depends(require_role("director"))]
InventoryStaff = Annotated[User, Depends(require_role("accountant", "director"))]

accountant_router = APIRouter(prefix="/accountant", tags=["бухгалтер"])
director_router = APIRouter(prefix="/director", tags=["director: отчёты бухгалтера"])


def branch_of(user: User) -> Branch:
    if user.branch is None:
        raise ApiError(403, "FORBIDDEN", "Вы не привязаны к филиалу")
    return user.branch


# ---------- Журнал расходов ----------
@accountant_router.get("/expenses", response_model=Envelope[list[ExpenseOut]])
async def expenses(me: Accountant, db: DB):
    return ok(await s.expenses(db, branch_of(me)))


@accountant_router.post("/expenses", response_model=Envelope[ExpenseOut], status_code=status.HTTP_201_CREATED)
async def add_expense(data: ExpenseIn, me: Accountant, db: DB):
    return ok(await s.add_expense(db, me, branch_of(me), data))


@accountant_router.put("/expenses/{entry_id}", response_model=Envelope[ExpenseOut])
async def update_expense(entry_id: uuid.UUID, data: ExpenseIn, me: Accountant, db: DB):
    return ok(await s.update_expense(db, me, branch_of(me), entry_id, data))


@accountant_router.delete("/expenses/{entry_id}", response_model=Envelope[dict])
async def delete_expense(entry_id: uuid.UUID, me: Accountant, db: DB):
    await s.delete_expense(db, me, branch_of(me), entry_id)
    return ok({"id": str(entry_id)})


@accountant_router.get("/employees", response_model=Envelope[list[Employee]])
async def employees(me: Accountant, db: DB):
    return ok([Employee(id=u.id, name=u.name, role=u.role) for u in await s.employees(db, branch_of(me).id)])


# ---------- Отчёты бухгалтера ----------
@accountant_router.get("/reports", response_model=Envelope[list[AccountantReportOut]])
async def reports(me: Accountant, db: DB):
    return ok([AccountantReportOut.model_validate(r) for r in await s.accountant_reports(db, branch_of(me))])


@accountant_router.post("/reports", response_model=Envelope[AccountantReportOut], status_code=status.HTTP_201_CREATED)
async def create_report(data: ReportPeriodIn, me: Accountant, db: DB):
    return ok(AccountantReportOut.model_validate(await s.create_report(db, me, branch_of(me), data.date_from, data.date_to)))


@accountant_router.put("/reports/{report_id}", response_model=Envelope[AccountantReportOut])
async def save_report(report_id: uuid.UUID, data: CommentIn, me: Accountant, db: DB):
    return ok(AccountantReportOut.model_validate(await s.save_comment(db, branch_of(me), report_id, data.comment)))


@accountant_router.post("/reports/{report_id}/send", response_model=Envelope[AccountantReportOut])
async def send_report(report_id: uuid.UUID, me: Accountant, db: DB):
    return ok(AccountantReportOut.model_validate(await s.send_report(db, me, branch_of(me), report_id)))


@director_router.get("/accountant-reports", response_model=Envelope[list[AccountantReportOut]])
async def director_list(me: Director, db: DB):
    return ok([AccountantReportOut.model_validate(r) for r in await s.director_reports(db, branch_of(me).id)])


@director_router.post("/accountant-reports/{report_id}/review", response_model=Envelope[AccountantReportOut])
async def director_review(report_id: uuid.UUID, data: ReviewIn, me: Director, db: DB):
    return ok(AccountantReportOut.model_validate(await s.review(db, me, report_id, data.accept, data.comment)))


# ---------- Инвентаризация ----------
@accountant_router.get("/inventory", response_model=Envelope[InventoryList])
async def inventory(me: InventoryStaff, db: DB):
    items, checks = await s.inventory(db, branch_of(me).id)
    return ok(InventoryList(items=[s.item_out(i) for i in items], checks=[s.check_out(c) for c in checks]))


@accountant_router.post("/inventory", response_model=Envelope[InventoryOut], status_code=status.HTTP_201_CREATED)
async def add_item(data: InventoryIn, me: InventoryStaff, db: DB):
    return ok(s.item_out(await s.add_item(db, me, branch_of(me).id, data)))


@accountant_router.patch("/inventory/{item_id}", response_model=Envelope[InventoryOut])
async def update_item(item_id: uuid.UUID, data: InventoryPatchIn, me: InventoryStaff, db: DB):
    return ok(s.item_out(await s.update_item(db, branch_of(me).id, item_id, data)))


@accountant_router.post("/inventory/checks", response_model=Envelope[InventoryCheckOut], status_code=status.HTTP_201_CREATED)
async def run_check(data: CheckIn, me: InventoryStaff, db: DB):
    return ok(s.check_out(await s.run_check(db, me, branch_of(me).id, data.results)))
