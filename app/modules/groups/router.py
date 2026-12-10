"""Группы.

/director/groups/...  — директор: группы своего филиала
/mentor/...           — ментор: свои группы, ученики, прогресс, AI-ментор
/progress/group       — ученик: своя группа
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.core.deps import DB, CurrentUser, require_role
from app.core.responses import ApiError, Envelope, ok
from app.modules.ai import service as ai
from app.modules.assessment import service as a
from app.modules.groups import service as g
from app.modules.requests import service as requests
from app.modules.requests.schemas import GroupDeleteRequestIn
from app.modules.groups.schemas import (
    DirectorGroupDetail,
    GroupAiIn,
    GroupAiInfo,
    GroupCreateIn,
    GroupDetail,
    GroupUpdateIn,
    GroupOut,
    MentorDashboard,
    MyGroupOut,
    StudentDetail,
)
from app.modules.users.models import User
from app.modules.users.schemas import to_list_item

Director = Annotated[User, Depends(require_role("director"))]
Mentor = Annotated[User, Depends(require_role("mentor"))]

# ---------- Директор ----------
director_router = APIRouter(prefix="/director/groups", tags=["director: группы"])


@director_router.get("", response_model=Envelope[list[GroupOut]])
async def director_groups(director: Director, db: DB, search: str | None = Query(None, max_length=100)):
    return ok(await g.groups_out(db, await g.list_branch_groups(db, director.branch_id, search)))


@director_router.post("", response_model=Envelope[GroupOut], status_code=status.HTTP_201_CREATED)
async def director_create(data: GroupCreateIn, director: Director, db: DB):
    return ok(await g.group_out(db, await g.create_group(db, director, data)))


@director_router.get("/{group_id}", response_model=Envelope[DirectorGroupDetail])
async def director_group(group_id: uuid.UUID, director: Director, db: DB):
    group = await g.get_for_director(db, director, group_id)
    members = await g.members_of(db, [group.id])
    return ok(DirectorGroupDetail(group=await g.group_out(db, group), members=[to_list_item(m) for m in members]))


@director_router.patch("/{group_id}", response_model=Envelope[GroupOut])
async def director_update(group_id: uuid.UUID, data: GroupUpdateIn, director: Director, db: DB):
    """Название, ментор, формат. Курс не меняется."""
    group = await g.get_for_director(db, director, group_id)
    return ok(await g.group_out(db, await g.update_group(db, director, group, data)))


@director_router.post("/{group_id}/delete-request", response_model=Envelope[GroupOut])
async def director_delete_request(group_id: uuid.UUID, data: GroupDeleteRequestIn, director: Director, db: DB):
    """Удалить группу можно только с разрешения SuperAdmin и только пустую."""
    group = await g.get_for_director(db, director, group_id)
    await requests.request_group_delete(db, director, group, data.comment)
    return ok(await g.group_out(db, group))


# ---------- Ментор ----------
mentor_router = APIRouter(prefix="/mentor", tags=["mentor: группы"])


@mentor_router.get("/dashboard", response_model=Envelope[MentorDashboard])
async def mentor_dashboard(mentor: Mentor, db: DB):
    groups = await g.list_mentor_groups(db, mentor)
    outs = await g.groups_out(db, groups)
    members = [m for group in groups for m in await g.member_rows(db, group)]
    pending = await a.mentor_submissions(db, [x.id for x in groups], "pending")
    return ok(
        MentorDashboard(
            groups_count=len(groups),
            students_count=len(members),
            avg_progress=round(sum(m.progress for m in members) / len(members)) if members else 0,
            groups=outs,
            pending_count=len(pending),
            pending=await a.submissions_out(db, pending[:5]),
            # отстающие: самый маленький прогресс (заблокированных не показываем)
            lagging=sorted((m for m in members if not m.is_blocked), key=lambda m: m.progress)[:5],
        )
    )


@mentor_router.get("/groups", response_model=Envelope[list[GroupOut]])
async def mentor_groups(mentor: Mentor, db: DB):
    return ok(await g.groups_out(db, await g.list_mentor_groups(db, mentor)))


@mentor_router.get("/groups/{group_id}", response_model=Envelope[GroupDetail])
async def mentor_group(group_id: uuid.UUID, mentor: Mentor, db: DB):
    group = await g.get_for_mentor(db, mentor, group_id)
    return ok(GroupDetail(group=await g.group_out(db, group), members=await g.member_rows(db, group)))


@mentor_router.get("/groups/{group_id}/ai", response_model=Envelope[GroupAiInfo])
async def mentor_group_ai(group_id: uuid.UUID, mentor: Mentor, db: DB):
    group = await g.get_for_mentor(db, mentor, group_id)
    return ok(GroupAiInfo(ai_mentor=group.ai_mentor, ai_hints_only=group.ai_hints_only, **await ai.group_info(db, group)))


@mentor_router.patch("/groups/{group_id}/ai", response_model=Envelope[GroupAiInfo])
async def mentor_set_ai(group_id: uuid.UUID, data: GroupAiIn, mentor: Mentor, db: DB):
    group = await g.get_for_mentor(db, mentor, group_id)
    group = await g.set_ai(db, group, data.ai_mentor, data.ai_hints_only)
    return ok(GroupAiInfo(ai_mentor=group.ai_mentor, ai_hints_only=group.ai_hints_only))


@mentor_router.get("/students/{student_id}", response_model=Envelope[StudentDetail])
async def mentor_student(student_id: uuid.UUID, mentor: Mentor, db: DB):
    student = await db.get(User, student_id)
    if student is None or student.role != "student" or student.group_id is None:
        raise ApiError(404, "ENTITY_NOT_FOUND", "Ученик не найден")
    group = await g.get_for_mentor(db, mentor, student.group_id)  # только ученик своей группы
    st = await g.track_stats(db, group.track_id, [student.id])
    rows = await g.student_progress_rows(db, student)
    item = to_list_item(student)
    item.progress = st.percent(student.id)
    subs = await a.mentor_submissions(db, [group.id])
    return ok(
        StudentDetail(
            student=item,
            modules=st.by_module(student.id, rows),
            submissions=await a.submissions_out(db, [x for x in subs if x.user_id == student.id]),
        )
    )


# ---------- Ученик ----------
student_router = APIRouter(tags=["обучение"])


@student_router.get("/progress/group", response_model=Envelope[MyGroupOut])
async def my_group(user: CurrentUser, db: DB):
    if user.group_id is None:
        raise ApiError(404, "ENTITY_NOT_FOUND", "Вы пока не в группе")
    group = await g.get_group(db, user.group_id)
    out = await g.group_out(db, group)
    return ok(
        MyGroupOut(
            id=group.id,
            name=group.name,
            format=group.format,
            room=group.room,
            schedule=group.schedule,
            mentor_name=out.mentor_name,
            ai_mentor=group.ai_mentor,
            ai_hints_only=group.ai_hints_only,
        )
    )
