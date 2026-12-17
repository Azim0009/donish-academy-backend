"""Управление пользователями.

/director/users/...    — директор, только свой филиал
/superadmin/users/...  — SuperAdmin, вся сеть
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import or_, select

from app.core.deps import DB, require_role
from app.core.responses import CamelModel, Envelope, PageMeta, ok
from app.modules.groups import service as groups
from app.modules.groups.models import Group
from app.modules.users import management as m
from app.modules.users.models import User
from app.modules.users.schemas import (
    AccessIn,
    PersonUpdateIn,
    UserCard,
    UserCreateIn,
    UserListItem,
    to_list_item,
)

Director = Annotated[User, Depends(require_role("director"))]
SuperAdmin = Annotated[User, Depends(require_role("super_admin"))]
Search = Annotated[str | None, Query(max_length=100)]

# ---------- Директор ----------
director_router = APIRouter(prefix="/director/users", tags=["director: пользователи"])


@director_router.get("", response_model=Envelope[list[UserListItem]])
async def director_list(
    director: Director,
    db: DB,
    role: str | None = None,
    search: Search = None,
    group_id: uuid.UUID | None = Query(None, alias="groupId"),
    page: int | None = Query(None, ge=1),
    page_size: int = Query(50, ge=1, le=100, alias="pageSize"),
):
    """Без page — весь список (для выбора в формах); с page — по 50 (страница «Ученики»)."""
    if page is None:
        users = await m.list_branch_users(db, director.branch_id, role, search, group_id)
        return ok(await m.with_login_locks(users))
    users, total = await m.list_branch_users_page(db, director.branch_id, role, search, group_id, page, page_size)
    return ok(await m.with_login_locks(users), PageMeta(page=page, page_size=page_size, total=total))


@director_router.post(
    "", response_model=Envelope[UserListItem], status_code=status.HTTP_201_CREATED
)
async def director_create(data: UserCreateIn, director: Director, db: DB):
    user = await m.create_branch_user(db, director, data)
    return ok(to_list_item(user))


@director_router.get("/{user_id}", response_model=Envelope[UserCard])
async def director_get(user_id: uuid.UUID, director: Director, db: DB):
    user = await m.get_for_director(db, director, user_id)
    # группы человека: ученика — его группа, ментора — группы, которые он ведёт
    rows = await db.execute(
        select(Group).where(or_(Group.mentor_id == user.id, Group.id == user.group_id))
    )
    outs = await groups.groups_out(db, list(rows.scalars()))
    item = (await m.with_login_locks([user]))[0]
    return ok(UserCard(user=item, groups=[o.model_dump(by_alias=True) for o in outs]))


@director_router.patch("/{user_id}", response_model=Envelope[UserListItem])
async def director_update(user_id: uuid.UUID, data: PersonUpdateIn, director: Director, db: DB):
    user = await m.get_for_director(db, director, user_id)
    m.director_can_manage(user)
    await m.tell_superadmins(db, director, user, "новый пароль" if data.password else "изменены данные")
    return ok(to_list_item(await m.update_person(db, director, user, data)))


@director_router.patch("/{user_id}/access", response_model=Envelope[UserListItem])
async def director_access(user_id: uuid.UUID, data: AccessIn, director: Director, db: DB):
    user = await m.get_for_director(db, director, user_id)
    m.director_can_manage(user)
    m.director_no_partner(user, "Менять роли и разделы")
    user = await m.set_access(db, director, user, data, allowed=set(m.DIRECTOR_ASSIGNABLE))
    return ok(to_list_item(user))


class LessonAccessIn(CamelModel):
    enabled: bool


@director_router.patch("/{user_id}/lesson-access", response_model=Envelope[UserListItem])
async def director_lesson_access(user_id: uuid.UUID, data: LessonAccessIn, director: Director, db: DB):
    """Ментор своего филиала может / не может добавлять модули и уроки."""
    user = await m.get_for_director(db, director, user_id)
    m.director_can_manage(user)
    user = await m.set_lesson_access(db, director, user, data.enabled)
    return ok((await m.with_login_locks([user]))[0])


@director_router.patch("/{user_id}/block", response_model=Envelope[UserListItem])
async def director_block(user_id: uuid.UUID, director: Director, db: DB):
    user = await m.get_for_director(db, director, user_id)
    m.director_can_manage(user)
    await m.tell_superadmins(db, director, user, "разблокирован" if user.is_blocked else "заблокирован")
    return ok(to_list_item(await m.toggle_block(db, director, user)))


@director_router.post("/{user_id}/unlock", response_model=Envelope[UserListItem])
async def director_unlock(user_id: uuid.UUID, director: Director, db: DB):
    """Снять блок входа после неверных паролей (сотрудник или ученик своего филиала)."""
    user = await m.get_for_director(db, director, user_id)
    m.director_can_manage(user)
    await m.tell_superadmins(db, director, user, "снят блок входа")
    await m.unlock_login(db, director, user)
    return ok((await m.with_login_locks([user]))[0])


@director_router.delete("/{user_id}", response_model=Envelope[None])
async def director_delete(user_id: uuid.UUID, director: Director, db: DB):
    user = await m.get_for_director(db, director, user_id)
    m.director_can_manage(user)
    m.director_no_partner(user, "Удалить")
    await m.delete_user(db, director, user)
    return ok(None)


# ---------- SuperAdmin ----------
super_router = APIRouter(prefix="/superadmin/users", tags=["superadmin: пользователи"])


@super_router.get("", response_model=Envelope[list[UserListItem]])
async def super_list(
    _: SuperAdmin,
    db: DB,
    role: str | None = None,
    branch_id: uuid.UUID | None = Query(None, alias="branchId"),
    search: Search = None,
):
    users = await m.list_all_users(db, role, branch_id, search)
    return ok([to_list_item(u) for u in users])


@super_router.patch("/{user_id}", response_model=Envelope[UserListItem])
async def super_update(user_id: uuid.UUID, data: PersonUpdateIn, admin: SuperAdmin, db: DB):
    user = await m.get_user(db, user_id)
    return ok(to_list_item(await m.update_person(db, admin, user, data)))


@super_router.patch("/{user_id}/access", response_model=Envelope[UserListItem])
async def super_access(user_id: uuid.UUID, data: AccessIn, admin: SuperAdmin, db: DB):
    user = await m.get_user(db, user_id)
    m.not_self(admin, user)
    user = await m.set_access(db, admin, user, data, allowed=m.SUPER_ASSIGNABLE)
    return ok(to_list_item(user))


@super_router.delete("/{user_id}", response_model=Envelope[None])
async def super_delete(user_id: uuid.UUID, admin: SuperAdmin, db: DB):
    user = await m.get_user(db, user_id)
    m.not_self(admin, user)
    await m.delete_user(db, admin, user)
    return ok(None)
