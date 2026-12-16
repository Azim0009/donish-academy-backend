"""Панель администратора (ресепшн филиала).

/administrator/dashboard        — главная: ученики, группы, свободные места, занятия сегодня
/administrator/students         — ученики филиала, запись нового ученика
/administrator/students/{id}/password — новый пароль ученику
/administrator/won-leads        — записались через продажи, аккаунта ещё нет
/administrator/payments         — оплаты за месяц и приём оплаты
/files-private/...              — фото чека по временной ссылке
"""

import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import FileResponse
from sqlalchemy import select

from app.core import storage
from app.core.deps import DB, require_role
from app.core.responses import ApiError, Envelope, ok
from app.modules.groups import service as groups
from app.modules.leads import service as leads
from app.modules.leads.schemas import LeadOut
from app.modules.payments import service as pay
from app.modules.payments.schemas import (
    AdministratorDashboard,
    PasswordIn,
    PaymentIn,
    PaymentOut,
    PaymentsMonth,
    StudentCreateIn,
    TodayGroup,
    MONTH_RE,
)
from app.modules.users import management
from app.modules.users.models import User
from app.modules.users.schemas import PersonUpdateIn, UserCreateIn, UserListItem, to_list_item

Administrator = Annotated[User, Depends(require_role("administrator"))]

admin_router = APIRouter(prefix="/administrator", tags=["администратор"])
files_router = APIRouter(tags=["файлы"])

DAYS = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]


def is_today(schedule: str) -> bool:
    """«Пн/Ср/Пт · 14:00–16:00» → есть ли сегодняшний день в расписании."""
    return DAYS[date.today().weekday()] in schedule.split(" · ")[0].split("/")


@admin_router.get("/dashboard", response_model=Envelope[AdministratorDashboard])
async def dashboard(admin: Administrator, db: DB):
    branch = pay.branch_of(admin)
    students = list(
        (
            await db.execute(
                select(User)
                .where(User.branch_id == branch.id, User.role == "student")
                .order_by(User.created_at.desc())
            )
        ).scalars()
    )
    branch_groups = await groups.list_branch_groups(db, branch.id, None)
    outs = await groups.groups_out(db, branch_groups)
    today = sorted(
        (
            TodayGroup(
                id=g.id, name=g.name, mentor_name=g.mentor_name,
                time=(g.schedule.split(" · ") + [""])[1],
                students_count=g.students_count, capacity=g.capacity,
            )
            for g in outs
            if is_today(g.schedule)
        ),
        key=lambda x: x.time,
    )
    return ok(
        AdministratorDashboard(
            students_count=len(students),
            active_count=sum(1 for s in students if not s.is_blocked),
            groups_count=len(outs),
            free_seats=sum(max(0, g.capacity - g.students_count) for g in outs),
            today=today,
            recent=[to_list_item(s) for s in students[:6]],
        )
    )


@admin_router.get("/students", response_model=Envelope[list[UserListItem]])
async def students(
    admin: Administrator,
    db: DB,
    search: str | None = Query(None, max_length=100),
    group_id: str | None = Query(None, alias="groupId"),
):
    try:
        gid = uuid.UUID(group_id) if group_id else None
    except ValueError:
        raise ApiError(422, "VALIDATION_ERROR", "Неверная группа") from None
    users = await management.list_branch_users(db, pay.branch_of(admin).id, "student", search, gid)
    return ok(await management.with_login_locks(users))


@admin_router.post("/students", response_model=Envelope[UserListItem], status_code=status.HTTP_201_CREATED)
async def create_student(data: StudentCreateIn, admin: Administrator, db: DB):
    branch = pay.branch_of(admin)
    lead = None
    if data.lead_id:
        try:
            lead = await leads.get(db, admin, uuid.UUID(data.lead_id))
        except ValueError:
            raise ApiError(422, "VALIDATION_ERROR", "Неверная заявка") from None
    user = await management.create_branch_user(
        db, admin,
        UserCreateIn(name=data.name, phone=data.phone, role="student", group_id=data.group_id or None, password=data.password),
    )
    if lead is not None and lead.branch_id == branch.id:
        # заявка закрыта: у ученика теперь есть аккаунт
        lead.student_id = user.id
        await db.commit()
    return ok(to_list_item(user))


@admin_router.post("/students/{student_id}/password", response_model=Envelope[UserListItem])
async def student_password(student_id: uuid.UUID, data: PasswordIn, admin: Administrator, db: DB):
    student = await pay.student_in_branch(db, admin, student_id)
    user = await management.update_person(db, admin, student, PersonUpdateIn(password=data.password))
    return ok(to_list_item(user))


@admin_router.post("/students/{student_id}/unlock", response_model=Envelope[UserListItem])
async def student_unlock(student_id: uuid.UUID, admin: Administrator, db: DB):
    """Ученик попал в блок входа после неверных паролей — администратор снимает блок."""
    student = await pay.student_in_branch(db, admin, student_id)
    await management.unlock_login(db, admin, student)
    return ok((await management.with_login_locks([student]))[0])


@admin_router.get("/won-leads", response_model=Envelope[list[LeadOut]])
async def won_leads(admin: Administrator, db: DB):
    """Записались через отдел продаж, а аккаунта ещё нет."""
    return ok([await leads.lead_out(db, x) for x in await leads.won_without_account(db, pay.branch_of(admin).id)])


@admin_router.get("/payments", response_model=Envelope[PaymentsMonth])
async def payments(admin: Administrator, db: DB, month: str | None = Query(None, max_length=7)):
    if month and not MONTH_RE.match(month):
        raise ApiError(422, "VALIDATION_ERROR", "Месяц в виде 2026-11")
    month = month or date.today().strftime("%Y-%m")
    return ok(await pay.month_table(db, pay.branch_of(admin), month))


@admin_router.post("/payments", response_model=Envelope[PaymentOut], status_code=status.HTTP_201_CREATED)
async def accept_payment(data: PaymentIn, admin: Administrator, db: DB):
    branch = pay.branch_of(admin)
    return ok(pay.payment_out(await pay.accept(db, admin, data), branch.name))


@files_router.get(f"{storage.PRIVATE_URL.removeprefix('/api/v1')}/{{path:path}}", include_in_schema=False)
async def private_file(path: str, exp: int, sig: str):
    return FileResponse(storage.private_file(path, exp, sig))
