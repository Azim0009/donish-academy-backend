"""«Обзор» и статистика (этап 8).

/director/dashboard, /director/statistics          — свой филиал
/superadmin/dashboard, /superadmin/finance, /superadmin/statistics — вся сеть
/staff/home                                         — главная бухгалтера, уборщика, продаж
"""

from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select

from app.core.deps import DB, CurrentUser, require_role
from app.core.responses import ApiError, Envelope, ok
from app.modules.analytics import service as an
from app.modules.assessment.models import Submission
from app.modules.audit import service as audit
from app.modules.audit.schemas import AuditLogOut
from app.modules.branches import service as branches
from app.modules.groups import service as groups
from app.modules.leads.models import Lead
from app.modules.learning.models import Track
from app.modules.requests.models import CrossRequest
from app.modules.requests.schemas import CrossRequestOut
from app.modules.users.models import User

Director = Annotated[User, Depends(require_role("director"))]
SuperAdmin = Annotated[User, Depends(require_role("super_admin"))]
Period = Query(7, ge=1, le=365)

router = APIRouter(tags=["обзор и статистика"])


def kpi(value: float, delta: float) -> dict:
    return {"value": value, "delta": delta}


async def growth_delta(db, branch_ids, days: int) -> float:
    """% роста учеников за период: сколько было в начале и сколько сейчас."""
    before = await an.students_count(db, branch_ids, an.now() - timedelta(days=days))
    return an.pct(await an.students_count(db, branch_ids), before)


@router.get("/director/dashboard", response_model=Envelope[dict])
async def director_dashboard(me: Director, db: DB, period: int = Period):
    branch = me.branch
    if branch is None:
        raise ApiError(403, "FORBIDDEN", "Вы не привязаны к филиалу")
    ids = [branch.id]
    group_list = await groups.groups_out(db, await groups.list_branch_groups(db, branch.id, None))
    mentors = list((await db.execute(select(User).where(User.branch_id == branch.id, User.role == "mentor"))).scalars())
    leads = list(
        (await db.execute(select(Lead).where(Lead.branch_id == branch.id, Lead.status == "new").order_by(Lead.created_at.desc()))).scalars()
    )
    cur, prev = await an.revenue(db, ids, period), await an.revenue(db, ids, period, period)
    pending = dict(
        (
            await db.execute(
                select(Submission.group_id, func.count())
                .where(Submission.group_id.in_([g.id for g in group_list]), Submission.status == "pending")
                .group_by(Submission.group_id)
            )
        ).all()
    ) if group_list else {}
    mentor_load = []
    for m in mentors:
        own = [g for g in group_list if g.mentor_id == m.id]
        n = sum(g.students_count for g in own)
        # нагрузка: ученики к максимуму (3 группы по 16)
        mentor_load.append({"id": str(m.id), "name": m.name, "groups": len(own), "students": n, "load": min(100, round(n / 48 * 100))})
    today = []
    for g in group_list:
        lesson = an.today_lesson(g.schedule, branch.time_zone or an.TZ)
        if lesson:
            today.append({"groupId": str(g.id), "groupName": g.name, "trackTitle": g.track_title,
                          "mentorName": g.mentor_name, **lesson})
    return ok({
        "period": period,
        "branchName": branch.name,
        "kpi": {
            "students": kpi(await an.students_count(db, ids), await growth_delta(db, ids, period)),
            "groups": kpi(len(group_list), 0.0),
            "mentors": kpi(len(mentors), 0.0),
            "applications": kpi(len(leads), 0.0),
            "revenue": kpi(cur, an.pct(cur, prev)),
        },
        "groups": [g.model_dump(mode="json", by_alias=True) for g in group_list],
        "mentorLoad": sorted(mentor_load, key=lambda x: -x["load"]),
        "applications": [{"id": str(x.id), "name": x.name, "source": x.source, "course": x.course,
                          "createdAt": x.created_at.isoformat()} for x in leads[:5]],
        "today": sorted(today, key=lambda x: x["startsAt"]),
        "reviews": [{"groupId": str(g.id), "groupName": g.name, "count": pending[g.id], "mentorName": g.mentor_name}
                    for g in group_list if pending.get(g.id)],
        "pendingTotal": sum(pending.values()),
    })


@router.get("/director/statistics", response_model=Envelope[dict])
async def director_statistics(me: Director, db: DB):
    ids = [me.branch_id]
    group_list = await groups.groups_out(db, await groups.list_branch_groups(db, me.branch_id, None))
    month_start = an.now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    students = list((await db.execute(select(User).where(User.branch_id == me.branch_id, User.role == "student"))).scalars())
    return ok({
        "daily": await an.daily_active(db, ids, 30),
        "registrations": await an.weekly_registrations(db, ids, 12),
        "byGroup": [{"name": g.name, "progress": g.avg_progress, "students": g.students_count} for g in group_list],
        "completedModules": await an.completed_modules(db, ids),
        "activeStudents": sum(1 for u in students if not u.is_blocked),
        "registrationsMonth": sum(1 for u in students if u.created_at >= month_start),
    })


async def branch_finance(db, days: int) -> list[dict]:
    """Выручка каждого филиала за период и прошлый такой же период."""
    all_branches = await branches.list_branches(db, None, None)
    end = an.now()
    cur = await an.revenue_by_branch(db, None, end - timedelta(days=days), end)
    prev = await an.revenue_by_branch(db, None, end - timedelta(days=2 * days), end - timedelta(days=days))
    paid = await an.paid_students(db, None, end - timedelta(days=max(days, 30)), end)
    rows = [
        {"branchId": str(b.id), "name": b.name, "status": b.status, "revenue": cur.get(b.id, 0),
         "previous": prev.get(b.id, 0), "delta": an.pct(cur.get(b.id, 0), prev.get(b.id, 0)),
         "students": b.students_count, "paidStudents": paid.get(b.id, 0)}
        for b in all_branches
    ]
    return sorted(rows, key=lambda x: -x["revenue"]), all_branches


@router.get("/superadmin/dashboard", response_model=Envelope[dict])
async def super_dashboard(_: SuperAdmin, db: DB, period: int = Period):
    fin, all_branches = await branch_finance(db, period)
    revenue = sum(f["revenue"] for f in fin)
    prev = sum(f["previous"] for f in fin)
    new_requests = list(
        (await db.execute(select(CrossRequest).where(CrossRequest.status == "new").order_by(CrossRequest.created_at.desc()))).scalars()
    )
    by_id = {f["branchId"]: f for f in fin}
    return ok({
        "period": period,
        "kpi": {
            "students": kpi(sum(b.students_count for b in all_branches), await growth_delta(db, None, period)),
            "courses": kpi(await db.scalar(select(func.count()).select_from(Track)), 0.0),
            "groups": kpi(sum(b.groups_count for b in all_branches), 0.0),
            "mentors": kpi(sum(b.mentors_count for b in all_branches), 0.0),
            "revenue": kpi(revenue, an.pct(revenue, prev)),
            "requests": kpi(len(new_requests), 0.0),
        },
        "ranking": [f for f in fin if f["revenue"] > 0][:5],
        "branches": [
            {**b.model_dump(mode="json", by_alias=True), "revenue": by_id[str(b.id)]["revenue"],
             "revenueDelta": by_id[str(b.id)]["delta"]}
            for b in all_branches
        ],
        "audit": [AuditLogOut.model_validate(x).model_dump(mode="json", by_alias=True) for x in await audit.list_logs(db, limit=5)],
        "requests": [CrossRequestOut.model_validate(x).model_dump(mode="json", by_alias=True) for x in new_requests[:3]],
        "newRequests": len(new_requests),
        "activeBranches": sum(1 for b in all_branches if b.status == "active"),
    })


@router.get("/superadmin/finance", response_model=Envelope[dict])
async def super_finance(_: SuperAdmin, db: DB, period: int = Query(30, ge=1, le=365)):
    fin, _b = await branch_finance(db, period)
    total = sum(f["revenue"] for f in fin)
    prev = sum(f["previous"] for f in fin)
    paid = sum(f["paidStudents"] for f in fin)
    students = sum(f["students"] for f in fin)
    return ok({
        "period": period,
        "total": total,
        "previous": prev,
        "delta": an.pct(total, prev),
        "avgCheck": round(total / paid / max(1, period / 30)) if paid else 0,
        "paidShare": round(paid / students * 100) if students else 0,
        "debtors": max(0, students - paid),
        "branches": fin,
        "daily": await an.daily_revenue(db, None, min(period, 90)),
    })


@router.get("/superadmin/statistics", response_model=Envelope[dict])
async def super_statistics(_: SuperAdmin, db: DB):
    all_branches = [b for b in await branches.list_branches(db, None, None) if b.students_count > 0]
    month_ago = an.now() - timedelta(days=30)
    compare = [
        {"name": b.name, "current": b.students_count, "previous": await an.students_count(db, [b.id], month_ago)}
        for b in all_branches
    ]
    completion = sorted(({"name": b.name, "value": b.completion_rate} for b in all_branches), key=lambda x: -x["value"])
    return ok({
        "growth": await an.weekly_growth(db, None, 12),
        "compare": compare,
        "completion": completion,
        "totals": {
            "students": sum(b.students_count for b in all_branches),
            "completion": round(sum(b.completion_rate for b in all_branches) / len(all_branches)) if all_branches else 0,
            "lessonsDone": await an.lessons_done(db, None),
            "activeWeek": await an.active_students(db, None, 7),
        },
    })


@router.get("/staff/home", response_model=Envelope[dict])
async def staff_home(me: CurrentUser, db: DB):
    """Главная сотрудника филиала: контакты руководства и занятия сегодня."""
    branch = me.branch
    if branch is None or me.role == "student":
        raise ApiError(403, "FORBIDDEN", "Нет доступа к разделу")
    bosses = (
        await db.execute(
            select(User).where(User.branch_id == branch.id, User.role.in_(("director", "administrator")),
                               User.is_blocked.is_(False)).order_by(User.role.desc(), User.name)
        )
    ).scalars()
    group_list = await groups.groups_out(db, await groups.list_branch_groups(db, branch.id, None))
    today = []
    for g in group_list:
        lesson = an.today_lesson(g.schedule, branch.time_zone or an.TZ)
        if lesson:
            today.append({"id": str(g.id), "name": g.name, "time": f"{lesson['from']}–{lesson['to']}",
                          "studentsCount": g.students_count})
    return ok({
        "branch": {"name": branch.name, "address": branch.address, "phone": branch.phone},
        "contacts": [{"name": u.name, "phone": u.phone or "", "role": u.role} for u in bosses],
        "today": sorted(today, key=lambda x: x["time"]),
    })
