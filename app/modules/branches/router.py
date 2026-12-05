"""Филиалы — раздел SuperAdmin (/superadmin/...). Другим ролям сюда нельзя."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.core.deps import DB, require_role
from app.modules.users.models import User
from app.core.responses import Envelope, ok
from app.modules.branches import service
from app.modules.branches.schemas import (
    BranchDetail,
    BranchIn,
    BranchOut,
    BranchStatusIn,
    DirectorIn,
)
from app.modules.users.schemas import UserListItem, to_list_item

router = APIRouter(prefix="/superadmin", tags=["superadmin: филиалы"])

SuperAdmin = Annotated[User, Depends(require_role("super_admin"))]


@router.get("/branches", response_model=Envelope[list[BranchOut]])
async def list_branches(
    _: SuperAdmin,
    db: DB,
    search: str | None = Query(None, max_length=100),
    status_: str | None = Query(None, alias="status"),
):
    return ok(await service.list_branches(db, search, status_))


@router.post(
    "/branches", response_model=Envelope[BranchOut], status_code=status.HTTP_201_CREATED
)
async def create_branch(data: BranchIn, admin: SuperAdmin, db: DB):
    return ok(await service.create_branch(db, admin, data))


@router.get("/branches/{branch_id}", response_model=Envelope[BranchDetail])
async def get_branch(branch_id: uuid.UUID, _: SuperAdmin, db: DB):
    return ok(await service.branch_detail(db, branch_id))


@router.put("/branches/{branch_id}", response_model=Envelope[BranchOut])
async def update_branch(branch_id: uuid.UUID, data: BranchIn, admin: SuperAdmin, db: DB):
    return ok(await service.update_branch(db, admin, branch_id, data))


@router.patch("/branches/{branch_id}/status", response_model=Envelope[BranchOut])
async def change_status(branch_id: uuid.UUID, data: BranchStatusIn, admin: SuperAdmin, db: DB):
    return ok(await service.change_status(db, admin, branch_id, data.status))


@router.post(
    "/branches/{branch_id}/directors",
    response_model=Envelope[UserListItem],
    status_code=status.HTTP_201_CREATED,
)
async def assign_director(branch_id: uuid.UUID, data: DirectorIn, admin: SuperAdmin, db: DB):
    user = await service.assign_director(db, admin, branch_id, data)
    return ok(to_list_item(user))


@router.get("/directors", response_model=Envelope[list[UserListItem]])
async def list_directors(_: SuperAdmin, db: DB, search: str | None = Query(None, max_length=100)):
    return ok([to_list_item(u) for u in await service.list_directors(db, search)])
