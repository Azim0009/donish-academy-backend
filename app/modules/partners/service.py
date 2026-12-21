"""Правила партнёров: кабинет, курсы с модулями и уроками, заявки, публичная страница."""

import re
import uuid

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.responses import ApiError
from app.modules.branches.models import Branch
from app.core.security import hash_password
from app.modules.audit import service as audit
from app.modules.notifications.service import notify
from app.modules.learning.schemas import CodeFiles, ExerciseData, LessonOut, LessonSummary, LessonUpdateIn, QuizQuestion
from app.modules.learning.service import clean_exercise, clean_quiz
from app.modules.partners.models import Partner, PartnerCourse, PartnerLesson, PartnerModule, PartnerStudent
from app.modules.partners.schemas import (
    CourseIn,
    CourseOut,
    CoursePatchIn,
    PartnerCreateIn,
    PartnerOut,
    PModuleOut,
    ReviewCourseOut,
    StudentOut,
)
from app.modules.users import repository as users_repo
from app.modules.users.models import User


def last9(phone: str) -> str:
    return "".join(c for c in phone if c.isdigit())[-9:]


# ---------- Партнёр ----------
async def partners_out(db: AsyncSession, partners: list[Partner]) -> list[PartnerOut]:
    """Список партнёров. Данные берём сразу по всем: 4 запроса на весь список, а не 4 на каждого партнёра."""
    if not partners:
        return []
    ids = [p.id for p in partners]
    users = {
        u.id: u
        for u in (await db.execute(select(User).where(User.id.in_([p.user_id for p in partners])))).scalars()
    }
    branch_ids = {u.branch_id for u in users.values() if u.branch_id}
    branches = (
        {b.id: b for b in (await db.execute(select(Branch).where(Branch.id.in_(branch_ids)))).scalars()}
        if branch_ids else {}
    )
    courses_by: dict[uuid.UUID, list[PartnerCourse]] = {}
    for c in (await db.execute(select(PartnerCourse).where(PartnerCourse.partner_id.in_(ids)))).scalars():
        courses_by.setdefault(c.partner_id, []).append(c)
    enrolled_by: dict[uuid.UUID, list[PartnerStudent]] = {}
    enrolled_rows = await db.execute(
        select(PartnerStudent).where(PartnerStudent.partner_id.in_(ids), PartnerStudent.status == "enrolled")
    )
    for st in enrolled_rows.scalars():
        enrolled_by.setdefault(st.partner_id, []).append(st)

    out = []
    for p in partners:
        user = users[p.user_id]
        branch = branches.get(user.branch_id) if user.branch_id else None
        courses = courses_by.get(p.id, [])
        enrolled = enrolled_by.get(p.id, [])
        price = {c.id: c.price_monthly for c in courses}
        out.append(PartnerOut(
            mode="offline" if branch else "online", branch_id=branch.id if branch else None,
            branch_name=branch.name if branch else None,
            id=p.id, user_id=p.user_id, name=user.name, phone=user.phone or "", email=user.email or "",
            code=p.code, specialty=p.specialty, bio=p.bio, share_percent=p.share_percent, is_active=p.is_active,
            created_at=p.created_at, courses_count=len(courses), students_count=len(enrolled), clicks=p.clicks,
            # доход партнёра в месяц: ученики × цена курса × доля
            monthly_income=round(sum(price.get(x.course_id, 0) for x in enrolled) * p.share_percent / 100),
        ))
    return out


async def partner_out(db: AsyncSession, p: Partner) -> PartnerOut:
    return (await partners_out(db, [p]))[0]


async def me(db: AsyncSession, user: User) -> Partner:
    p = await db.scalar(select(Partner).where(Partner.user_id == user.id))
    if p is None:
        raise ApiError(403, "FORBIDDEN", "Профиль партнёра не найден")
    return p


async def _free_code(db: AsyncSession, login: str) -> str:
    """Внутренний код партнёра из логина: aliev.firuz → aliev-firuz (если занят — aliev-firuz-2)."""
    base = re.sub(r"[^a-z0-9]+", "-", login.lower()).strip("-")[:26] or "partner"
    code, n = base, 2
    while await db.scalar(select(Partner).where(Partner.code == code)):
        code, n = f"{base}-{n}", n + 1
    return code


async def partner_branch(db: AsyncSession, mode: str, branch_id: uuid.UUID | None) -> uuid.UUID | None:
    """Онлайн — без филиала. Офлайн — нужен существующий активный филиал."""
    if mode == "online":
        return None
    branch = await db.get(Branch, branch_id) if branch_id else None
    if branch is None or branch.status != "active":
        message = "Выберите активный филиал"
        raise ApiError(422, "VALIDATION_ERROR", message, {"branchId": message})
    return branch.id


async def create_partner(db: AsyncSession, admin: User, data: PartnerCreateIn) -> Partner:
    if data.code and await db.scalar(select(Partner).where(Partner.code == data.code)):
        raise ApiError(409, "CONFLICT", "Такой код уже занят")
    branch_id = await partner_branch(db, data.mode, data.branch_id)
    email = f"{data.login}@{settings.staff_email_domain}"
    if await users_repo.get_by_email(db, email):
        raise ApiError(409, "EMAIL_ALREADY_EXISTS", "Логин уже занят")
    user = User(
        email=email, phone=data.phone, name=data.name.strip(), password_hash=hash_password(data.password),
        role="partner", branch_id=branch_id, is_blocked=False, language="ru", theme="light", xp=0,
    )
    db.add(user)
    await db.flush()
    code = data.code or await _free_code(db, data.login)
    p = Partner(user_id=user.id, code=code, specialty=data.specialty.strip(), bio="",
                share_percent=data.share_percent, is_active=True, clicks=0)
    db.add(p)
    audit.record(db, admin, "Create", "Partner", f"Добавлен партнёр: {user.name}", entity_id=user.id)
    await db.commit()
    await db.refresh(p)
    return p


async def patch_partner(
    db: AsyncSession, admin: User, partner_id: uuid.UUID, is_active: bool | None, share: int | None,
    mode: str | None = None, branch_id: uuid.UUID | None = None,
) -> Partner:
    p = await db.get(Partner, partner_id)
    if p is None:
        raise ApiError(404, "ENTITY_NOT_FOUND", "Партнёр не найден")
    if mode is not None:
        new_branch = await partner_branch(db, mode, branch_id)
        user = await db.get(User, p.user_id)  # меняем объект, чтобы ответ сразу показал новый филиал
        user.branch_id = new_branch
    if share is not None:
        p.share_percent = share
    if is_active is not None:
        p.is_active = is_active
        # выключили партнёра — он не может войти
        await db.execute(update(User).where(User.id == p.user_id).values(is_blocked=not is_active))
    audit.record(db, admin, "Update", "Partner", f"Партнёр {p.code}: изменён", entity_id=p.user_id)
    await db.commit()
    await db.refresh(p)
    return p


# ---------- Курсы ----------
async def student_counts(db: AsyncSession, course_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
    """Сколько учеников учится на каждом курсе — одним запросом на весь список."""
    if not course_ids:
        return {}
    rows = await db.execute(
        select(PartnerStudent.course_id, func.count()).where(
            PartnerStudent.course_id.in_(course_ids), PartnerStudent.status == "enrolled"
        ).group_by(PartnerStudent.course_id)
    )
    return {course_id: n for course_id, n in rows.all()}


async def course_out(db: AsyncSession, c: PartnerCourse, counts: dict[uuid.UUID, int] | None = None) -> CourseOut:
    # counts — уже посчитанные ученики для списка курсов; для одного курса считаем сами
    if counts is not None:
        students = counts.get(c.id, 0)
    else:
        students = await db.scalar(
            select(func.count()).select_from(PartnerStudent)
            .where(PartnerStudent.course_id == c.id, PartnerStudent.status == "enrolled")
        )
    return CourseOut(
        id=c.id, partner_id=c.partner_id, title=c.title, description=c.description, level=c.level,
        format=c.format, price_monthly=c.price_monthly, duration_months=c.duration_months,
        lessons_count=c.lessons_count, status=c.status, review_comment=c.review_comment or "",
        students_count=students, created_at=c.created_at,
    )


async def courses_out(db: AsyncSession, cs: list[PartnerCourse]) -> list[CourseOut]:
    counts = await student_counts(db, [c.id for c in cs])
    return [await course_out(db, c, counts) for c in cs]


async def my_course(db: AsyncSession, p: Partner, course_id: uuid.UUID) -> PartnerCourse:
    c = await db.get(PartnerCourse, course_id)
    if c is None or c.partner_id != p.id:
        raise ApiError(404, "ENTITY_NOT_FOUND", "Курс не найден")
    return c


async def courses(db: AsyncSession, p: Partner) -> list[PartnerCourse]:
    rows = await db.execute(select(PartnerCourse).where(PartnerCourse.partner_id == p.id).order_by(PartnerCourse.created_at))
    return list(rows.scalars())


async def create_course(db: AsyncSession, p: Partner, data: CourseIn) -> PartnerCourse:
    c = PartnerCourse(partner_id=p.id, status="draft", **{k: (v.strip() if isinstance(v, str) else v) for k, v in data.model_dump().items()})
    db.add(c)
    await db.commit()
    await db.refresh(c)
    return c


async def patch_course(db: AsyncSession, p: Partner, course_id: uuid.UUID, data: CoursePatchIn) -> PartnerCourse:
    c = await my_course(db, p, course_id)
    fields = {k: v for k, v in data.model_dump(exclude_unset=True).items() if v is not None}
    unpublish = fields.pop("status", None) == "draft"
    for k, v in fields.items():
        setattr(c, k, v.strip() if isinstance(v, str) else v)
    if unpublish:
        c.status = "draft"
    elif fields:
        await changed(db, c.id)
    await db.commit()
    await db.refresh(c)
    return c


async def delete_course(db: AsyncSession, p: Partner, course_id: uuid.UUID) -> None:
    c = await my_course(db, p, course_id)
    busy = await db.scalar(
        select(func.count()).select_from(PartnerStudent)
        .where(PartnerStudent.course_id == c.id, PartnerStudent.status != "rejected")
    )
    if busy:
        raise ApiError(409, "CONFLICT", "На курсе есть ученики — снимите его с публикации вместо удаления")
    await db.delete(c)  # модули и уроки удалятся вместе с курсом
    await db.commit()


# ---------- Проверка курса ----------
# Онлайн-партнёр (без филиала) → проверяет SuperAdmin; офлайн → директор его филиала.
async def reviewers(db: AsyncSession, p: Partner) -> tuple[list[uuid.UUID], str]:
    user = await db.get(User, p.user_id)
    if user.branch_id is None:
        q = select(User.id).where(User.role == "super_admin", User.is_blocked.is_(False))
        return list((await db.execute(q)).scalars()), "/super-admin/partner-review"
    q = select(User.id).where(User.branch_id == user.branch_id, User.role == "director")
    return list((await db.execute(q)).scalars()), "/director/review"


async def changed(db: AsyncSession, course_id: uuid.UUID) -> None:
    """Партнёр изменил курс.

    На проверке — снимаем с проверки (снова «черновик»): проверяющий не должен принять то,
    чего не видел. Опубликован — снова уходит на проверку.
    """
    c = await db.get(PartnerCourse, course_id)
    if c.status == "pending":
        c.status = "draft"
        return
    if c.status != "published":
        return
    c.status, c.review_comment = "pending", ""
    p = await db.get(Partner, c.partner_id)
    ids, link = await reviewers(db, p)
    user = await db.get(User, p.user_id)
    notify(db, ids, "Курс партнёра изменён", f"{user.name} изменил(а) курс «{c.title}». Проверьте снова.", link=link)


async def submit_course(db: AsyncSession, p: Partner, course_id: uuid.UUID) -> PartnerCourse:
    c = await my_course(db, p, course_id)
    if c.status in ("pending", "published"):
        raise ApiError(409, "CONFLICT", "Курс уже на проверке или опубликован")
    has_lessons = await db.scalar(
        select(func.count()).select_from(PartnerLesson)
        .join(PartnerModule, PartnerModule.id == PartnerLesson.module_id)
        .where(PartnerModule.course_id == c.id)
    )
    if not has_lessons:
        raise ApiError(422, "VALIDATION_ERROR", "Добавьте хотя бы один урок перед отправкой")
    c.status, c.review_comment = "pending", ""
    ids, link = await reviewers(db, p)
    user = await db.get(User, p.user_id)
    notify(db, ids, "Курс партнёра на проверку", f"{user.name} отправил(а) курс «{c.title}».", link=link)
    await db.commit()
    await db.refresh(c)
    return c


def is_super(user: User) -> bool:
    """У мульти-роли SuperAdmin важнее: он проверяет онлайн-партнёров."""
    return "super_admin" in user.all_roles


async def review_scope(db: AsyncSession, reviewer: User, c: PartnerCourse) -> Partner:
    """Чужой курс не виден: SuperAdmin — только онлайн-партнёры, директор — офлайн своего филиала."""
    p = await db.get(Partner, c.partner_id)
    partner_user = await db.get(User, p.user_id)
    if is_super(reviewer):
        allowed = partner_user.branch_id is None
    else:
        allowed = partner_user.branch_id is not None and partner_user.branch_id == reviewer.branch_id
    if not allowed:
        raise ApiError(404, "ENTITY_NOT_FOUND", "Курс не найден")
    return p


async def review_out(
    db: AsyncSession, c: PartnerCourse, p: Partner,
    counts: dict[uuid.UUID, int] | None = None, name: str | None = None,
) -> "ReviewCourseOut":
    if name is None:
        name = (await db.get(User, p.user_id)).name
    return ReviewCourseOut(course=await course_out(db, c, counts), partner_name=name, modules=await modules(db, c.id))


async def review_queue(db: AsyncSession, reviewer: User) -> list["ReviewCourseOut"]:
    q = (
        select(PartnerCourse, Partner, User.name)
        .join(Partner, Partner.id == PartnerCourse.partner_id)
        .join(User, User.id == Partner.user_id)
        .where(PartnerCourse.status == "pending")
        .order_by(PartnerCourse.updated_at)
    )
    q = q.where(User.branch_id.is_(None)) if is_super(reviewer) else q.where(User.branch_id == reviewer.branch_id)
    rows = (await db.execute(q)).all()
    counts = await student_counts(db, [c.id for c, _, _ in rows])
    return [await review_out(db, c, p, counts, name) for c, p, name in rows]


async def review_course(db: AsyncSession, reviewer: User, course_id: uuid.UUID) -> tuple[PartnerCourse, Partner]:
    c = await db.get(PartnerCourse, course_id)
    if c is None:
        raise ApiError(404, "ENTITY_NOT_FOUND", "Курс не найден")
    return c, await review_scope(db, reviewer, c)


async def review_lesson(db: AsyncSession, reviewer: User, lesson_id: uuid.UUID) -> LessonOut:
    lesson = await db.get(PartnerLesson, lesson_id)
    m = await db.get(PartnerModule, lesson.module_id) if lesson else None
    if m is None:
        raise ApiError(404, "ENTITY_NOT_FOUND", "Урок не найден")
    await review_course(db, reviewer, m.course_id)
    return lesson_out(lesson, m)


async def decide(db: AsyncSession, reviewer: User, course_id: uuid.UUID, comment: str | None) -> PartnerCourse:
    """comment=None → «Принято» (опубликован); иначе «Вернуть» с комментарием."""
    c, p = await review_course(db, reviewer, course_id)
    if c.status != "pending":
        raise ApiError(409, "CONFLICT", "Курс не на проверке")
    link = f"/partner/courses/{c.id}"
    if comment is None:
        c.status, c.review_comment = "published", ""
        notify(db, p.user_id, f"Принято: {c.title}", "Курс опубликован.", kind="success", link=link)
        audit.record(db, reviewer, "Update", "PartnerCourse", f"Курс партнёра принят: «{c.title}»", entity_id=c.id)
    else:
        c.status, c.review_comment = "returned", comment.strip()
        notify(db, p.user_id, f"Вернули на доработку: {c.title}", comment.strip(), kind="warning", link=link)
        audit.record(db, reviewer, "Update", "PartnerCourse", f"Курс партнёра возвращён: «{c.title}»", entity_id=c.id)
    await db.commit()
    await db.refresh(c)
    return c


# ---------- Модули и уроки ----------
def summary(lesson: PartnerLesson) -> LessonSummary:
    return LessonSummary(
        id=lesson.id, title=lesson.title, order=lesson.position, duration_minutes=lesson.duration_minutes,
        has_video=bool(lesson.video_url), has_exercise=bool(lesson.exercise), quiz_count=len(lesson.quiz or []),
    )


async def modules(db: AsyncSession, course_id: uuid.UUID) -> list[PModuleOut]:
    mods = list((await db.execute(select(PartnerModule).where(PartnerModule.course_id == course_id).order_by(PartnerModule.position))).scalars())
    # уроки всех модулей — одним запросом (а не по запросу на каждый модуль)
    lessons_by: dict[uuid.UUID, list[PartnerLesson]] = {}
    if mods:
        rows = await db.execute(
            select(PartnerLesson).where(PartnerLesson.module_id.in_([m.id for m in mods])).order_by(PartnerLesson.position)
        )
        for x in rows.scalars():
            lessons_by.setdefault(x.module_id, []).append(x)
    return [
        PModuleOut(id=m.id, course_id=m.course_id, title=m.title, description=m.description,
                   order=m.position, lessons=[summary(x) for x in lessons_by.get(m.id, [])])
        for m in mods
    ]


async def sync_lessons_count(db: AsyncSession, course_id: uuid.UUID) -> None:
    """Количество уроков курса = реальные уроки в конструкторе (если они уже есть)."""
    n = await db.scalar(
        select(func.count()).select_from(PartnerLesson)
        .join(PartnerModule, PartnerModule.id == PartnerLesson.module_id)
        .where(PartnerModule.course_id == course_id)
    )
    if n:
        c = await db.get(PartnerCourse, course_id)
        c.lessons_count = n


async def add_module(db: AsyncSession, p: Partner, course_id: uuid.UUID, title: str, description: str) -> PartnerModule:
    c = await my_course(db, p, course_id)
    last = await db.scalar(select(func.max(PartnerModule.position)).where(PartnerModule.course_id == c.id))
    m = PartnerModule(course_id=c.id, title=title.strip(), description=description.strip(), position=(last or 0) + 1)
    db.add(m)
    await changed(db, m.course_id)
    await db.commit()
    await db.refresh(m)
    return m


async def reorder(db: AsyncSession, p: Partner, course_id: uuid.UUID, ids: list[uuid.UUID]) -> None:
    c = await my_course(db, p, course_id)
    mods = {m.id: m for m in (await db.execute(select(PartnerModule).where(PartnerModule.course_id == c.id))).scalars()}
    if len(ids) != len(mods) or set(ids) != set(mods):
        raise ApiError(400, "VALIDATION_ERROR", "Неверный порядок модулей")
    for i, mid in enumerate(ids, 1):
        mods[mid].position = i
    await changed(db, c.id)
    await db.commit()


async def my_module(db: AsyncSession, p: Partner, module_id: uuid.UUID) -> PartnerModule:
    m = await db.get(PartnerModule, module_id)
    if m is None:
        raise ApiError(404, "ENTITY_NOT_FOUND", "Модуль не найден")
    await my_course(db, p, m.course_id)
    return m


async def patch_module(db: AsyncSession, p: Partner, module_id: uuid.UUID, title: str | None, description: str | None) -> PartnerModule:
    m = await my_module(db, p, module_id)
    if title is not None:
        m.title = title.strip()
    if description is not None:
        m.description = description.strip()
    await changed(db, m.course_id)
    await db.commit()
    await db.refresh(m)
    return m


async def delete_module(db: AsyncSession, p: Partner, module_id: uuid.UUID) -> None:
    m = await my_module(db, p, module_id)
    course_id = m.course_id
    await db.delete(m)
    await db.flush()
    rest = (await db.execute(select(PartnerModule).where(PartnerModule.course_id == course_id).order_by(PartnerModule.position))).scalars()
    for i, x in enumerate(rest, 1):
        x.position = i
    await sync_lessons_count(db, course_id)
    await changed(db, course_id)
    await db.commit()


async def add_lesson(db: AsyncSession, p: Partner, module_id: uuid.UUID, title: str, duration: int) -> PartnerLesson:
    m = await my_module(db, p, module_id)
    last = await db.scalar(select(func.max(PartnerLesson.position)).where(PartnerLesson.module_id == m.id))
    lesson = PartnerLesson(
        module_id=m.id, title=title.strip(), position=(last or 0) + 1, duration_minutes=duration,
        theory_content=f"## {title.strip()}\n\nНапишите здесь конспект урока.", video_url="",
        example_code={}, exercise=None, quiz=[],
    )
    db.add(lesson)
    await db.flush()
    await sync_lessons_count(db, m.course_id)
    await changed(db, m.course_id)
    await db.commit()
    await db.refresh(lesson)
    return lesson


async def my_lesson(db: AsyncSession, p: Partner, lesson_id: uuid.UUID) -> tuple[PartnerLesson, PartnerModule]:
    lesson = await db.get(PartnerLesson, lesson_id)
    if lesson is None:
        raise ApiError(404, "ENTITY_NOT_FOUND", "Урок не найден")
    return lesson, await my_module(db, p, lesson.module_id)


def lesson_out(lesson: PartnerLesson, m: PartnerModule) -> LessonOut:
    return LessonOut(
        id=lesson.id, module_id=m.id, module_title=m.title, track_id=m.course_id, title=lesson.title,
        order=lesson.position, theory_content=lesson.theory_content, video_url=lesson.video_url,
        example_code=CodeFiles(**(lesson.example_code or {})), duration_minutes=lesson.duration_minutes,
        xp_reward=0, exercise=ExerciseData(**{**(lesson.exercise or {}), "id": str(lesson.id)}),
        quiz=[QuizQuestion(**q) for q in lesson.quiz or []], next_lesson_id=None,
    )


async def save_lesson(db: AsyncSession, p: Partner, lesson_id: uuid.UUID, data: LessonUpdateIn) -> tuple[PartnerLesson, PartnerModule]:
    lesson, m = await my_lesson(db, p, lesson_id)
    exercise = clean_exercise(data.exercise)  # те же правила, что у курсов академии
    quiz = clean_quiz(data.quiz)
    lesson.title = data.title.strip()
    lesson.duration_minutes = data.duration_minutes
    lesson.theory_content = data.theory_content
    lesson.video_url = data.video_url
    lesson.example_code = data.example_code.model_dump()
    lesson.exercise = exercise
    lesson.quiz = quiz
    await changed(db, m.course_id)
    await db.commit()
    await db.refresh(lesson)
    return lesson, m


async def delete_lesson(db: AsyncSession, p: Partner, lesson_id: uuid.UUID) -> None:
    lesson, m = await my_lesson(db, p, lesson_id)
    await db.delete(lesson)
    await db.flush()
    rest = (await db.execute(select(PartnerLesson).where(PartnerLesson.module_id == m.id).order_by(PartnerLesson.position))).scalars()
    for i, x in enumerate(rest, 1):
        x.position = i
    await sync_lessons_count(db, m.course_id)
    await changed(db, m.course_id)
    await db.commit()


# ---------- Заявки ----------
async def student_out(db: AsyncSession, s: PartnerStudent) -> StudentOut:
    c = await db.get(PartnerCourse, s.course_id)
    return StudentOut(id=s.id, partner_id=s.partner_id, name=s.name, phone=s.phone, course_id=s.course_id,
                      course_title=c.title if c else "", status=s.status, created_at=s.created_at)


async def students(db: AsyncSession, p: Partner) -> list[PartnerStudent]:
    rows = await db.execute(select(PartnerStudent).where(PartnerStudent.partner_id == p.id).order_by(PartnerStudent.created_at.desc()))
    return list(rows.scalars())


async def set_student_status(db: AsyncSession, p: Partner, student_id: uuid.UUID, status: str) -> PartnerStudent:
    s = await db.get(PartnerStudent, student_id)
    if s is None or s.partner_id != p.id:
        raise ApiError(404, "ENTITY_NOT_FOUND", "Заявка не найдена")
    s.status = status
    await db.commit()
    await db.refresh(s)
    return s


# ---------- Ученики партнёра (добавляет сам партнёр) ----------
async def add_student(db: AsyncSession, p: Partner, name: str, phone: str, course_id: uuid.UUID) -> PartnerStudent:
    c = await db.get(PartnerCourse, course_id)
    if c is None or c.partner_id != p.id:
        raise ApiError(400, "VALIDATION_ERROR", "Выберите курс")
    mine = (await db.execute(select(PartnerStudent.phone).where(PartnerStudent.course_id == c.id))).scalars()
    if any(last9(x) == last9(phone) for x in mine):
        raise ApiError(409, "CONFLICT", "Этот ученик уже записан на этот курс")
    s = PartnerStudent(partner_id=p.id, course_id=c.id, name=name.strip(), phone=phone.strip(), status="enrolled")
    db.add(s)
    await db.commit()
    await db.refresh(s)
    return s
