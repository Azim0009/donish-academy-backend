"""Выключенные разделы — проверка на бэкенде (не только меню во фронтенде).

Два выключателя (как во фронтенде src/core/auth/access.ts):
  user.denied_sections   — директор/SuperAdmin выключил раздел конкретному сотруднику;
  branch.features        — SuperAdmin выключил функцию всему филиалу.
Если раздел выключен — API отвечает 403, даже если запрос отправить напрямую (Swagger, Postman).

Раздел относится к роли (`administrator.payments` — раздел администратора). Проверяем только разделы
ролей, которые у человека есть; SuperAdmin разделами не ограничивается.
"""

from fastapi import Depends, Request

from app.core.deps import CurrentUser
from app.core.responses import ApiError
from app.modules.users.models import User

# функция филиала → её разделы (как BRANCH_FEATURES во фронтенде, src/core/navigation/branchFeatures.ts)
BRANCH_FEATURES: dict[str, list[str]] = {
    "courses": ["director.tracks", "student.tracks"],
    "groups": ["director.groups", "mentor.groups"],
    "live": ["mentor.live", "student.live"],
    "homework": ["mentor.reviewQueue"],
    "reception": ["administrator.students"],
    "statistics": ["director.statistics"],
    "contracts": ["director.contracts"],
}

# начало адреса API (без /api/v1) → раздел(ы). Подходит хотя бы один включённый — пускаем.
ROUTES: list[tuple[str, tuple[str, ...]]] = [
    # администратор
    ("/administrator/payments", ("administrator.payments",)),
    ("/administrator/students", ("administrator.students",)),
    ("/administrator/won-leads", ("administrator.students",)),
    # бухгалтер
    ("/accountant/expenses", ("accountant.expenses",)),
    ("/accountant/employees", ("accountant.expenses",)),
    ("/accountant/inventory", ("accountant.inventory",)),
    ("/accountant/reports", ("accountant.reports",)),
    # директор
    ("/director/users", ("director.staff", "director.students", "director.mentors")),
    ("/director/groups", ("director.groups",)),
    ("/director/tracks", ("director.tracks",)),
    ("/director/modules", ("director.tracks",)),
    ("/director/lessons", ("director.tracks",)),
    ("/director/review", ("director.tracks",)),
    ("/partner-review", ("director.tracks",)),
    ("/director/contract", ("director.contracts",)),
    ("/director/reports", ("director.reports",)),
    ("/director/accountant-reports", ("director.reports",)),
    ("/director/statistics", ("director.statistics",)),
    # ментор
    ("/mentor/groups", ("mentor.groups",)),
    ("/mentor/students", ("mentor.groups",)),
    ("/mentor/scores", ("mentor.groups",)),
    ("/mentor/extra-exam", ("mentor.groups",)),
    ("/mentor/live-sessions", ("mentor.live",)),
    ("/mentor/submissions", ("mentor.reviewQueue",)),
    ("/mentor/course-builder", ("mentor.course",)),
    ("/mentor/lessons", ("mentor.course",)),
    ("/mentor/tracks", ("mentor.course",)),
    ("/mentor/modules", ("mentor.course",)),
    ("/mentor/draft-", ("mentor.course",)),
    # партнёр
    ("/partner/courses", ("partner.courses",)),
    ("/partner/modules", ("partner.courses",)),
    ("/partner/lessons", ("partner.courses",)),
    ("/partner/students", ("partner.students",)),
    # общие разделы: у каждой роли свой
    ("/leads", ("administrator.leads", "director.leads", "sales.leads")),
    ("/tasks", tuple(f"{r}.tasks" for r in ("accountant", "administrator", "cleaner", "director", "mentor", "sales"))),
]


def off_by_branch(user: User) -> set[str]:
    features = user.branch.features if user.branch else None
    if features is None:  # не задано — всё включено
        return set()
    return {s for key, sections in BRANCH_FEATURES.items() if key not in features for s in sections}


def section_allowed(user: User, section: str) -> bool:
    return section not in (user.denied_sections or []) and section not in off_by_branch(user)


def sections_for(path: str) -> tuple[str, ...]:
    path = path.removeprefix("/api/v1")
    best = ""
    found: tuple[str, ...] = ()
    for prefix, sections in ROUTES:
        if path.startswith(prefix) and len(prefix) > len(best):
            best, found = prefix, sections
    return found


async def section_guard(request: Request, user: CurrentUser) -> None:
    if "super_admin" in user.all_roles:
        return
    path = request.url.path.removeprefix("/api/v1")
    # директор без филиала (ошибка настройки) не должен видеть «все филиалы»
    if user.branch_id is None and path.startswith(("/director", "/partner-review")):
        raise ApiError(403, "BRANCH_ACCESS_DENIED", "Вы не привязаны к филиалу. Обратитесь к SuperAdmin")
    roles = set(user.all_roles)
    mine = [s for s in sections_for(request.url.path) if s.split(".")[0] in roles]
    if mine and not any(section_allowed(user, s) for s in mine):
        raise ApiError(403, "SECTION_DISABLED", "Этот раздел для вас выключен. Обратитесь к директору")


SectionGuard = Depends(section_guard)
