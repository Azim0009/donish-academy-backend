"""Партнёры.

/partner/...                 — кабинет партнёра: обзор, курсы, модули, уроки, ученики
/superadmin/partners         — SuperAdmin: список, новый партнёр, включить/выключить, доля
/partner-review/...          — проверка курсов партнёров: SuperAdmin (онлайн) и директор (офлайн своего филиала)
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy import select

from app.core.deps import DB, require_role
from app.core.responses import ApiError, CamelModel, Envelope, ok
from app.modules.learning.schemas import LessonOut, LessonUpdateIn
from app.modules.partners import service as s
from app.modules.partners.models import Partner
from app.modules.partners.schemas import (
    Builder,
    CourseIn,
    CourseOut,
    CoursePatchIn,
    LessonCreateIn,
    ModuleIn,
    ModulePatchIn,
    PartnerCreateIn,
    PartnerOut,
    PartnerPatchIn,
    PModuleOut,
    ReturnCourseIn,
    ReviewCourseOut,
    StudentAddIn,
    StudentOut,
    StudentStatusIn,
)
from app.modules.users.models import User

PartnerUser = Annotated[User, Depends(require_role("partner"))]
SuperAdmin = Annotated[User, Depends(require_role("super_admin"))]

partner_router = APIRouter(prefix="/partner", tags=["партнёр"])
super_router = APIRouter(prefix="/superadmin/partners", tags=["superadmin: партнёры"])
Reviewer = Annotated[User, Depends(require_role("super_admin", "director"))]
review_router = APIRouter(prefix="/partner-review", tags=["проверка курсов партнёров"])


class ReorderIn(CamelModel):
    ids: list[uuid.UUID]


# ---------- Кабинет ----------
@partner_router.get("/dashboard", response_model=Envelope[dict])
async def dashboard(me: PartnerUser, db: DB):
    p = await s.me(db, me)
    out = await s.partner_out(db, p)
    apps = await s.students(db, p)
    return ok({
        "partner": out.model_dump(mode="json", by_alias=True),
        "clicks": p.clicks,
        "applications": len(apps),
        "enrolled": sum(1 for x in apps if x.status == "enrolled"),
        "monthlyIncome": out.monthly_income,
        "recent": [(await s.student_out(db, x)).model_dump(mode="json", by_alias=True) for x in apps[:5]],
    })


@partner_router.get("/courses", response_model=Envelope[list[CourseOut]])
async def courses(me: PartnerUser, db: DB):
    p = await s.me(db, me)
    return ok([await s.course_out(db, c) for c in await s.courses(db, p)])


@partner_router.post("/courses", response_model=Envelope[CourseOut], status_code=status.HTTP_201_CREATED)
async def create_course(data: CourseIn, me: PartnerUser, db: DB):
    return ok(await s.course_out(db, await s.create_course(db, await s.me(db, me), data)))


@partner_router.patch("/courses/{course_id}", response_model=Envelope[CourseOut])
async def patch_course(course_id: uuid.UUID, data: CoursePatchIn, me: PartnerUser, db: DB):
    return ok(await s.course_out(db, await s.patch_course(db, await s.me(db, me), course_id, data)))


@partner_router.delete("/courses/{course_id}", response_model=Envelope[None])
async def delete_course(course_id: uuid.UUID, me: PartnerUser, db: DB):
    await s.delete_course(db, await s.me(db, me), course_id)
    return ok(None)


@partner_router.post("/courses/{course_id}/submit", response_model=Envelope[CourseOut])
async def submit_course(course_id: uuid.UUID, me: PartnerUser, db: DB):
    return ok(await s.course_out(db, await s.submit_course(db, await s.me(db, me), course_id)))


@partner_router.get("/courses/{course_id}/modules", response_model=Envelope[Builder])
async def builder(course_id: uuid.UUID, me: PartnerUser, db: DB):
    c = await s.my_course(db, await s.me(db, me), course_id)
    return ok(Builder(course=await s.course_out(db, c), modules=await s.modules(db, c.id)))


@partner_router.post("/courses/{course_id}/modules", response_model=Envelope[PModuleOut], status_code=status.HTTP_201_CREATED)
async def add_module(course_id: uuid.UUID, data: ModuleIn, me: PartnerUser, db: DB):
    m = await s.add_module(db, await s.me(db, me), course_id, data.title, data.description)
    return ok(PModuleOut(id=m.id, course_id=m.course_id, title=m.title, description=m.description, order=m.position))


@partner_router.post("/courses/{course_id}/modules/reorder", response_model=Envelope[list[PModuleOut]])
async def reorder(course_id: uuid.UUID, data: ReorderIn, me: PartnerUser, db: DB):
    await s.reorder(db, await s.me(db, me), course_id, data.ids)
    return ok(await s.modules(db, course_id))


@partner_router.patch("/modules/{module_id}", response_model=Envelope[PModuleOut])
async def patch_module(module_id: uuid.UUID, data: ModulePatchIn, me: PartnerUser, db: DB):
    m = await s.patch_module(db, await s.me(db, me), module_id, data.title, data.description)
    return ok(PModuleOut(id=m.id, course_id=m.course_id, title=m.title, description=m.description, order=m.position))


@partner_router.delete("/modules/{module_id}", response_model=Envelope[None])
async def delete_module(module_id: uuid.UUID, me: PartnerUser, db: DB):
    await s.delete_module(db, await s.me(db, me), module_id)
    return ok(None)


@partner_router.post("/modules/{module_id}/lessons", response_model=Envelope[LessonOut], status_code=status.HTTP_201_CREATED)
async def add_lesson(module_id: uuid.UUID, data: LessonCreateIn, me: PartnerUser, db: DB):
    p = await s.me(db, me)
    lesson = await s.add_lesson(db, p, module_id, data.title, data.duration_minutes)
    _, m = await s.my_lesson(db, p, lesson.id)
    return ok(s.lesson_out(lesson, m))


@partner_router.get("/lessons/{lesson_id}", response_model=Envelope[LessonOut])
async def lesson(lesson_id: uuid.UUID, me: PartnerUser, db: DB):
    return ok(s.lesson_out(*await s.my_lesson(db, await s.me(db, me), lesson_id)))


@partner_router.put("/lessons/{lesson_id}", response_model=Envelope[LessonOut])
async def save_lesson(lesson_id: uuid.UUID, data: LessonUpdateIn, me: PartnerUser, db: DB):
    return ok(s.lesson_out(*await s.save_lesson(db, await s.me(db, me), lesson_id, data)))


@partner_router.delete("/lessons/{lesson_id}", response_model=Envelope[None])
async def delete_lesson(lesson_id: uuid.UUID, me: PartnerUser, db: DB):
    await s.delete_lesson(db, await s.me(db, me), lesson_id)
    return ok(None)


@partner_router.get("/students", response_model=Envelope[list[StudentOut]])
async def students(me: PartnerUser, db: DB):
    p = await s.me(db, me)
    return ok([await s.student_out(db, x) for x in await s.students(db, p)])


@partner_router.post("/students", response_model=Envelope[StudentOut], status_code=status.HTTP_201_CREATED)
async def add_student(data: StudentAddIn, me: PartnerUser, db: DB):
    p = await s.me(db, me)
    return ok(await s.student_out(db, await s.add_student(db, p, data.name, data.phone, data.course_id)))


@partner_router.patch("/students/{student_id}", response_model=Envelope[StudentOut])
async def student_status(student_id: uuid.UUID, data: StudentStatusIn, me: PartnerUser, db: DB):
    return ok(await s.student_out(db, await s.set_student_status(db, await s.me(db, me), student_id, data.status)))


# ---------- SuperAdmin ----------
@super_router.get("", response_model=Envelope[list[PartnerOut]])
async def partners(_: SuperAdmin, db: DB):
    rows = (await db.execute(select(Partner).order_by(Partner.created_at))).scalars()
    return ok([await s.partner_out(db, p) for p in rows])


@super_router.post("", response_model=Envelope[PartnerOut], status_code=status.HTTP_201_CREATED)
async def create_partner(data: PartnerCreateIn, admin: SuperAdmin, db: DB):
    return ok(await s.partner_out(db, await s.create_partner(db, admin, data)))


@super_router.patch("/{partner_id}", response_model=Envelope[PartnerOut])
async def patch_partner(partner_id: uuid.UUID, data: PartnerPatchIn, admin: SuperAdmin, db: DB):
    return ok(await s.partner_out(db, await s.patch_partner(
        db, admin, partner_id, data.is_active, data.share_percent, data.mode, data.branch_id
    )))


# ---------- Проверка курсов партнёров ----------
@review_router.get("", response_model=Envelope[list[ReviewCourseOut]])
async def review_queue(user: Reviewer, db: DB):
    return ok(await s.review_queue(db, user))


@review_router.get("/courses/{course_id}", response_model=Envelope[ReviewCourseOut])
async def review_course(course_id: uuid.UUID, user: Reviewer, db: DB):
    return ok(await s.review_out(db, *await s.review_course(db, user, course_id)))


@review_router.get("/lessons/{lesson_id}", response_model=Envelope[LessonOut])
async def review_lesson(lesson_id: uuid.UUID, user: Reviewer, db: DB):
    return ok(await s.review_lesson(db, user, lesson_id))


@review_router.post("/courses/{course_id}/approve", response_model=Envelope[CourseOut])
async def approve_course(course_id: uuid.UUID, user: Reviewer, db: DB):
    return ok(await s.course_out(db, await s.decide(db, user, course_id, None)))


@review_router.post("/courses/{course_id}/return", response_model=Envelope[CourseOut])
async def return_course(course_id: uuid.UUID, data: ReturnCourseIn, user: Reviewer, db: DB):
    return ok(await s.course_out(db, await s.decide(db, user, course_id, data.comment)))
