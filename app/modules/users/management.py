"""Управление пользователями: директор — в своём филиале, SuperAdmin — во всей сети.

Главные правила:
- директор видит и меняет только людей своего филиала (ensure_branch);
- директор не трогает директоров и SuperAdmin и не выдаёт эти роли;
- блокировка и новый пароль сразу выкидывают человека со всех устройств.
"""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.search import like_pattern
from app.core.config import settings
from app.core.deps import ensure_branch
from app.core.responses import ApiError
from app.core.security import hash_password
from app.modules.contracts import service as contracts
from app.modules.audit import service as audit
from app.modules.auth import sessions
from app.modules.auth.keys import user_login_key
from app.modules.groups import service as groups
from app.modules.notifications.service import link_for, notify
from app.modules.users import repository as users_repo
from app.modules.users.models import ROLES, User, UserRole
from app.modules.users.schemas import AccessIn, PersonUpdateIn, UserCreateIn, UserListItem, to_list_item

# кого директор может добавить и какие роли выдать (как DIRECTOR_ASSIGNABLE во фронтенде)
DIRECTOR_ASSIGNABLE = ("administrator", "mentor", "accountant", "cleaner", "sales")
# эти роли выдаёт только SuperAdmin
TOP_ROLES = ("director", "super_admin")


def _uuid(value: str, field: str) -> uuid.UUID:
    try:
        return uuid.UUID(value)
    except ValueError:
        raise ApiError(422, "VALIDATION_ERROR", "Проверьте поля", {field: "Неверный id"}) from None


def not_found() -> ApiError:
    return ApiError(404, "ENTITY_NOT_FOUND", "Пользователь не найден")


def forbidden(message: str = "Нет прав") -> ApiError:
    return ApiError(403, "FORBIDDEN", message)


# ---------- Списки ----------
def _search(query, search: str | None):
    if not search:
        return query
    like = like_pattern(search)
    return query.where(
        or_(User.name.ilike(like), User.email.ilike(like), User.phone.ilike(like))
    )


def _has_role(role: str):
    """Основная роль или дополнительная (мульти-роль)."""
    extra = select(UserRole.user_id).where(UserRole.role == role)
    return or_(User.role == role, User.id.in_(extra))


async def list_branch_users(
    db: AsyncSession,
    branch_id: uuid.UUID,
    role: str | None,
    search: str | None,
    group_id: uuid.UUID | None = None,
) -> list[User]:
    """Директор: люди его филиала. role=staff — все сотрудники (не ученики и не директор)."""
    return list((await db.execute(_branch_users_query(branch_id, role, search, group_id))).scalars())


def _branch_users_query(branch_id: uuid.UUID, role: str | None, search: str | None, group_id: uuid.UUID | None):
    query = select(User).where(User.branch_id == branch_id).order_by(User.created_at.desc())
    if group_id:
        query = query.where(User.group_id == group_id)
    if role == "staff":
        query = query.where(or_(*[_has_role(r) for r in DIRECTOR_ASSIGNABLE]))
    elif role:
        query = query.where(_has_role(role))
    return _search(query, search)


async def list_branch_users_page(
    db: AsyncSession, branch_id: uuid.UUID, role: str | None, search: str | None,
    group_id: uuid.UUID | None, page: int, page_size: int,
) -> tuple[list[User], int]:
    """Одна страница людей филиала + сколько всего (для «Ученики» — их могут быть тысячи)."""
    query = _branch_users_query(branch_id, role, search, group_id)
    total = await db.scalar(select(func.count()).select_from(query.order_by(None).subquery()))
    rows = await db.execute(query.limit(page_size).offset((page - 1) * page_size))
    return list(rows.scalars()), total or 0


async def list_all_users(
    db: AsyncSession, role: str | None, branch_id: uuid.UUID | None, search: str | None
) -> list[User]:
    """SuperAdmin: все пользователи сети."""
    query = select(User).order_by(User.created_at.desc())
    if role:
        query = query.where(_has_role(role))
    if branch_id:
        query = query.where(User.branch_id == branch_id)
    return list((await db.execute(_search(query, search))).scalars())


# ---------- Один пользователь ----------
async def get_user(db: AsyncSession, user_id: uuid.UUID) -> User:
    user = await users_repo.get_by_id(db, user_id)
    if user is None:
        raise not_found()
    return user


async def get_for_director(db: AsyncSession, director: User, user_id: uuid.UUID) -> User:
    """Человек из филиала директора. Чужой филиал — 403 BRANCH_ACCESS_DENIED."""
    user = await get_user(db, user_id)
    ensure_branch(director, user.branch_id)
    return user


def director_can_manage(user: User) -> None:
    # смотрим ВСЕ роли: у ментора может быть доп. роль «директор» — тогда он тоже «сверху»
    if set(user.all_roles) & set(TOP_ROLES):
        raise forbidden("Директора и SuperAdmin меняет только SuperAdmin")


def is_partner(user: User) -> bool:
    return "partner" in user.all_roles


def director_no_partner(user: User, what: str) -> None:
    """Офлайн-партнёром директор управляет (пароль, блок), но удаляет и меняет роли только SuperAdmin."""
    if is_partner(user):
        raise forbidden(f"{what} партнёра может только SuperAdmin")


async def tell_superadmins(db: AsyncSession, director: User, user: User, action: str) -> None:
    """Директор что-то сделал с офлайн-партнёром — SuperAdmin должен быть в курсе."""
    if not is_partner(user):
        return
    ids = list(
        (await db.execute(select(User.id).where(User.role == "super_admin", User.is_blocked.is_(False)))).scalars()
    )
    branch = director.branch.name if director.branch else ""
    notify(db, ids, f"Партнёр {user.name}: {action}", f"Директор {director.name} ({branch})",
           kind="warning", link="/super-admin/partners")


# ---------- Создание (директор) ----------
async def create_branch_user(db: AsyncSession, director: User, data: UserCreateIn) -> User:
    if data.role != "student" and data.role not in DIRECTOR_ASSIGNABLE:
        raise forbidden("Эту должность директор назначить не может")

    email = None
    if data.role == "student":
        # ученик входит по последним 9 цифрам телефона — они не должны повторяться
        last9 = "".join(ch for ch in data.phone if ch.isdigit())[-9:]
        if await users_repo.get_student_by_phone(db, last9):
            raise ApiError(409, "CONFLICT", "Ученик с таким телефоном уже есть")
    else:
        if not data.login:
            raise ApiError(422, "VALIDATION_ERROR", "Проверьте поля", {"login": "Введите логин"})
        email = f"{data.login}@{settings.staff_email_domain}"
        if await users_repo.get_by_email(db, email):
            raise ApiError(409, "EMAIL_ALREADY_EXISTS", "Такой логин уже занят")

    user = User(
        email=email,
        phone=data.phone,
        name=data.name,
        password_hash=hash_password(data.password),
        role=data.role,
        branch_id=director.branch_id,
        is_blocked=False,
        language="ru",
        theme="light",
        xp=0,
        denied_sections=[],
    )
    if data.role == "student" and data.group_id:
        await groups.put_student_in_group(db, director, user, _uuid(data.group_id, "groupId"))
    db.add(user)
    await db.flush()
    await contracts.make_contract(db, user)  # администратору и ментору — договор с его ФИО
    who = "ученик" if data.role == "student" else "сотрудник"
    audit.record(
        db, director, "Create", "User", f"Добавлен {who}: {user.name} ({data.role})",
        branch=director.branch, entity_id=user.id,
    )
    await db.commit()
    await db.refresh(user)
    return user


# ---------- Изменение ----------
async def update_person(db: AsyncSession, actor: User, user: User, data: PersonUpdateIn) -> User:
    if data.name is not None:
        user.name = data.name
    if data.first_name is not None:
        user.first_name = data.first_name or None
    if data.last_name is not None:
        user.last_name = data.last_name or None
    if data.phone is not None:
        if user.role == "student":
            # ученик входит по последним 9 цифрам телефона — как при создании, они не должны повторяться
            last9 = "".join(ch for ch in data.phone if ch.isdigit())[-9:]
            other = await users_repo.get_student_by_phone(db, last9)
            if other is not None and other.id != user.id:
                raise ApiError(409, "CONFLICT", "Ученик с таким телефоном уже есть", {"phone": "Этот номер уже у другого ученика"})
        user.phone = data.phone
    if "phone2" in data.model_fields_set:
        user.phone2 = data.phone2
    if data.password:
        user.password_hash = hash_password(data.password)
    note = " и новый пароль" if data.password else ""
    audit.record(
        db, actor, "Update", "User", f"Изменены данные{note}: {user.name}",
        branch=user.branch, entity_id=user.id,
    )
    await db.commit()
    await db.refresh(user)
    if data.password:
        # новый пароль — старые входы на всех устройствах больше не работают
        await sessions.end_all_sessions(user.id)
        # и блок входа после неверных паролей снимается
        await sessions.clear_fails(user_login_key(user))
    return user


async def set_access(
    db: AsyncSession, actor: User, user: User, data: AccessIn, allowed: set[str]
) -> User:
    """Дополнительные роли и выключенные разделы. Основную роль не меняем."""
    wanted = [r for r in dict.fromkeys(data.roles) if r != user.role]
    bad = [r for r in wanted if r not in allowed]
    if bad:
        raise forbidden("Эту роль может дать только SuperAdmin")

    # меняем только разницу: лишние роли убираем, новые добавляем
    current = {r.role: r for r in user.extra_roles}
    for role, link in current.items():
        if role not in wanted:
            user.extra_roles.remove(link)
    for role in wanted:
        if role not in current:
            user.extra_roles.append(UserRole(role=role))
    user.denied_sections = list(dict.fromkeys(data.denied_sections))
    roles = ", ".join([user.role, *wanted])
    audit.record(
        db, actor, "AssignRole", "User", f"Доступ {user.name}: роли {roles}",
        branch=user.branch, entity_id=user.id,
    )
    await db.commit()
    await db.refresh(user)
    return user


async def toggle_block(db: AsyncSession, actor: User, user: User) -> User:
    user.is_blocked = not user.is_blocked
    what = "Заблокирован" if user.is_blocked else "Разблокирован"
    audit.record(
        db, actor, "Block", "User", f"{what}: {user.name}",
        branch=user.branch, entity_id=user.id,
    )
    await db.commit()
    await db.refresh(user)
    if user.is_blocked:
        # заблокированный вылетает сразу, даже если он сейчас на сайте
        await sessions.end_all_sessions(user.id)
    return user


async def delete_user(db: AsyncSession, actor: User, user: User) -> None:
    audit.record(
        db, actor, "Delete", "User", f"Удалён пользователь: {user.name} ({user.role})",
        branch=user.branch, entity_id=user.id,
    )
    await db.delete(user)
    await db.commit()
    await sessions.end_all_sessions(user.id)


# доп. роли, которые даёт SuperAdmin: все, кроме SuperAdmin и ученика
SUPER_ASSIGNABLE = set(ROLES) - {"super_admin", "student"}


def not_self(current: User, target: User) -> None:
    if current.id == target.id:
        raise forbidden("Свой аккаунт так менять нельзя")


# ---------- Блок входа после неверных паролей ----------
async def with_login_locks(users: list[User]) -> list[UserListItem]:
    """Список для панели + у кого сейчас блок входа и до какого времени."""
    keys = {u.id: user_login_key(u) for u in users}
    left = await sessions.locked_until_map(list(set(keys.values())))
    now = datetime.now(UTC)
    items = []
    for u in users:
        item = to_list_item(u)
        seconds = left.get(keys[u.id])
        if seconds:
            item.login_locked_until = now + timedelta(seconds=seconds)
        items.append(item)
    return items


async def unlock_login(db: AsyncSession, actor: User, user: User) -> None:
    """Администратор / директор снимает блок входа: можно входить сразу, попытки с нуля."""
    await sessions.clear_fails(user_login_key(user))
    audit.record(
        db, actor, "Update", "User", f"Снят блок входа: {user.name}",
        branch=user.branch, entity_id=user.id,
    )
    await db.commit()


# ---------- Доступ ментора к созданию уроков ----------
async def set_lesson_access(db: AsyncSession, director: User, user: User, enabled: bool) -> User:
    """Директор даёт или забирает у ментора своего филиала право добавлять модули и уроки."""
    if "mentor" not in user.all_roles:
        message = "Доступ к созданию уроков даётся только ментору"
        raise ApiError(422, "VALIDATION_ERROR", message, {"enabled": message})
    if bool(user.can_create_lessons) == enabled:
        return user
    user.can_create_lessons = enabled
    what = "дал" if enabled else "забрал"
    audit.record(
        db, director, "Update", "User", f"Директор {what} доступ к созданию уроков: {user.name}",
        branch=user.branch, entity_id=user.id,
    )
    notify(
        db, user.id,
        "Вам дали доступ к созданию уроков" if enabled else "Доступ к созданию уроков закрыт",
        "Теперь вы можете добавлять модули и уроки в курс своей группы. Новое уходит на проверку директору."
        if enabled else "Добавлять модули и уроки больше нельзя. Править существующие уроки можно.",
        kind="info", link=link_for("mentor", "groups"),
    )
    await db.commit()
    await db.refresh(user)
    return user
