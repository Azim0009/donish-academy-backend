"""Правила филиалов: список, создание, изменение, статус, назначение директора."""

import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.search import like_pattern
from app.modules.analytics import service as analytics
from app.modules.contracts import service as contracts
from app.modules.groups.models import Group
from app.modules.learning.models import Track
from app.core import storage
from app.core.config import settings
from app.core.responses import ApiError
from app.core.security import hash_password
from app.modules.audit import service as audit
from app.modules.branches.models import Branch
from app.modules.audit.schemas import AuditLogOut
from app.modules.branches.schemas import BranchDetail, BranchIn, BranchOut, DirectorIn
from app.modules.users import repository as users_repo
from app.modules.users.models import ROLES, User, UserRole
from app.modules.users.schemas import to_list_item

# доп. роли, которые можно дать директору (не ученик и не SuperAdmin)
EXTRA_ROLES_ALLOWED = set(ROLES) - {"super_admin", "student", "director"}


STATUS_RU = {
    "draft": "черновик",
    "active": "активен",
    "suspended": "приостановлен",
    "archived": "в архиве",
}


def not_found() -> ApiError:
    return ApiError(404, "ENTITY_NOT_FOUND", "Филиал не найден")


async def _counts(db: AsyncSession, branch_ids: list[uuid.UUID]) -> dict:
    """Сколько учеников и менторов в каждом филиале — один запрос на все филиалы."""
    rows = await db.execute(
        select(User.branch_id, User.role, func.count())
        .where(User.branch_id.in_(branch_ids), User.role.in_(("student", "mentor")))
        .group_by(User.branch_id, User.role)
    )
    counts: dict = {}
    for branch_id, role, n in rows:
        counts[(branch_id, role)] = n
    return counts


async def _director_names(db: AsyncSession, branch_ids: list[uuid.UUID]) -> dict:
    """Имя первого (самого раннего) директора каждого филиала."""
    rows = await db.execute(
        select(User.branch_id, User.name)
        .where(User.branch_id.in_(branch_ids), User.role == "director")
        .order_by(User.created_at)
    )
    names: dict = {}
    for branch_id, name in rows:
        names.setdefault(branch_id, name)
    return names


async def _to_out(db: AsyncSession, branches: list[Branch]) -> list[BranchOut]:
    ids = [b.id for b in branches]
    counts = await _counts(db, ids)
    directors = await _director_names(db, ids)
    groups = dict(
        (await db.execute(select(Group.branch_id, func.count()).where(Group.branch_id.in_(ids)).group_by(Group.branch_id))).all()
    )
    courses = dict(
        (await db.execute(select(Track.branch_id, func.count()).where(Track.branch_id.in_(ids)).group_by(Track.branch_id))).all()
    )
    completion = await analytics.completion_by_branch(db, ids)
    return [
        BranchOut(
            id=b.id,
            name=b.name,
            status=b.status,
            address=b.address,
            phone=b.phone,
            phone2=b.phone2,
            email=b.email,
            time_zone=b.time_zone,
            description=b.description,
            photo_url=b.photo_url,
            features=b.features,
            latitude=b.latitude,
            longitude=b.longitude,
            created_at=b.created_at,
            director_name=directors.get(b.id),
            students_count=counts.get((b.id, "student"), 0),
            mentors_count=counts.get((b.id, "mentor"), 0),
            groups_count=groups.get(b.id, 0),
            courses_count=courses.get(b.id, 0),
            completion_rate=completion.get(b.id, 0),
        )
        for b in branches
    ]


async def list_branches(db: AsyncSession, search: str | None, status: str | None) -> list[BranchOut]:
    query = select(Branch).order_by(Branch.created_at)
    if status and status != "all":
        query = query.where(Branch.status == status)
    if search:
        like = like_pattern(search)
        # ищем и по имени директора, как в моках
        director = select(User.branch_id).where(User.role == "director", User.name.ilike(like))
        query = query.where(or_(Branch.name.ilike(like), Branch.id.in_(director)))
    branches = list((await db.execute(query)).scalars())
    return await _to_out(db, branches)


async def get_branch(db: AsyncSession, branch_id: uuid.UUID) -> Branch:
    branch = await db.get(Branch, branch_id)
    if branch is None:
        raise not_found()
    return branch


async def branch_detail(db: AsyncSession, branch_id: uuid.UUID) -> BranchDetail:
    branch = await get_branch(db, branch_id)
    directors = (
        await db.execute(
            select(User)
            .where(User.branch_id == branch.id, User.role == "director")
            .order_by(User.created_at)
        )
    ).scalars()
    [out] = await _to_out(db, [branch])
    logs = await audit.list_logs(db, branch_id=branch.id, limit=50)
    return BranchDetail(
        branch=out,
        directors=[to_list_item(u) for u in directors],
        growth=await analytics.weekly_growth(db, [branch.id], 12),
        audit=[AuditLogOut.model_validate(log) for log in logs],
    )


def _photo(new: str | None, old: str | None) -> str | None:
    """Новая картинка (data URL) — сохраняем; старая ссылка — оставляем; пусто — убираем."""
    if not new:
        return None
    if new.startswith("data:"):
        return storage.save_image(new, "branches", public=True, field="photoUrl")
    if new == old:
        return old
    raise ApiError(422, "VALIDATION_ERROR", "Проверьте поля", {"photoUrl": "Загрузите картинку"})


def _apply(branch: Branch, data: BranchIn) -> None:
    branch.name = data.name
    branch.status = data.status
    branch.address = data.address
    branch.phone = data.phone
    branch.phone2 = data.phone2
    branch.email = str(data.email).lower()
    branch.time_zone = data.time_zone
    branch.description = data.description
    branch.features = data.features
    if (data.latitude is None) != (data.longitude is None):
        raise ApiError(422, "VALIDATION_ERROR", "Проверьте поля", {"location": "Поставьте точку на карте"})
    branch.latitude, branch.longitude = data.latitude, data.longitude
    branch.photo_url = _photo(data.photo_url, branch.photo_url)


async def create_branch(db: AsyncSession, actor: User, data: BranchIn) -> BranchOut:
    branch = Branch()
    _apply(branch, data)
    db.add(branch)
    await db.flush()  # чтобы у филиала появился id для журнала
    audit.record(
        db, actor, "Create", "Branch", f"Создан филиал «{branch.name}»",
        branch=branch, entity_id=branch.id,
    )
    await db.commit()
    await db.refresh(branch)
    [out] = await _to_out(db, [branch])
    return out


async def update_branch(
    db: AsyncSession, actor: User, branch_id: uuid.UUID, data: BranchIn
) -> BranchOut:
    branch = await get_branch(db, branch_id)
    _apply(branch, data)
    audit.record(
        db, actor, "Update", "Branch", f"Изменены данные филиала «{branch.name}»",
        branch=branch, entity_id=branch.id,
    )
    await db.commit()
    await db.refresh(branch)
    [out] = await _to_out(db, [branch])
    return out


async def change_status(
    db: AsyncSession, actor: User, branch_id: uuid.UUID, status: str
) -> BranchOut:
    branch = await get_branch(db, branch_id)
    old = branch.status
    branch.status = status
    audit.record(
        db, actor, "ChangeStatus", "Branch",
        f"Статус филиала «{branch.name}»: {STATUS_RU[old]} → {STATUS_RU[status]}",
        branch=branch, entity_id=branch.id,
    )
    await db.commit()
    await db.refresh(branch)
    [out] = await _to_out(db, [branch])
    return out


async def assign_director(
    db: AsyncSession, actor: User, branch_id: uuid.UUID, data: DirectorIn
) -> User:
    branch = await get_branch(db, branch_id)
    email = f"{data.login}@{settings.staff_email_domain}"
    if await users_repo.get_by_email(db, email):
        raise ApiError(409, "EMAIL_ALREADY_EXISTS", "Такой логин уже занят")

    extra = [r for r in dict.fromkeys(data.roles) if r in EXTRA_ROLES_ALLOWED]
    user = User(
        email=email,
        phone=data.phone,
        phone2=data.phone2,
        name=data.name,
        first_name=data.first_name,
        last_name=data.last_name,
        password_hash=hash_password(data.password),
        role="director",
        branch_id=branch.id,
        is_blocked=False,
        language="ru",
        theme="light",
        xp=0,
        denied_sections=data.denied_sections,
        extra_roles=[UserRole(role=r) for r in extra],
        # паспорт — в закрытую папку, наружу не отдаётся
        passport_front=storage.save_image(
            data.passport_front, "passports", public=False, field="passportFront"
        ),
        passport_back=storage.save_image(
            data.passport_back, "passports", public=False, field="passportBack"
        ),
    )
    db.add(user)
    await db.flush()
    await contracts.make_contract(db, user)  # договор с ФИО директора — сразу
    audit.record(
        db, actor, "AssignRole", "User", f"Назначен директор филиала: {user.name}",
        branch=branch, entity_id=user.id,
    )
    await db.commit()
    await db.refresh(user)
    return user


async def list_directors(db: AsyncSession, search: str | None) -> list[User]:
    query = select(User).where(User.role == "director").order_by(User.created_at)
    if search:
        like = like_pattern(search)
        branch_names = select(Branch.id).where(Branch.name.ilike(like))
        query = query.where(
            or_(User.name.ilike(like), User.email.ilike(like), User.branch_id.in_(branch_names))
        )
    return list((await db.execute(query)).scalars())
