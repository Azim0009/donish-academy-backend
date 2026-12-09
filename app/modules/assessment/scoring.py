"""Правила баллов — копия src/shared/lib/scoring.ts фронтенда.

Неделя = 3 урока, максимум 100: посещение 3×2 + ДЗ 3×10 + бонус 14 + экзамен 50.
Итог месяца = (неделя 1 + 2 + 3 + 4) ÷ 4: 80+ — переходит, 75–79 — доп. экзамен, <75 — повтор.
Неделя завершена, когда выставлен экзамен недели.
"""

from datetime import date

MAX = {"att": 2, "hw": 10, "bonus": 14, "exam": 50, "week": 100}
PASS = 80
EXTRA_MIN = 75
WEEKS = 4
MONTHS = 3


def limit_of(key: str) -> int:
    if key.startswith("a"):
        return MAX["att"]
    if key.startswith("h"):
        return MAX["hw"]
    return MAX["bonus"] if key == "bonus" else MAX["exam"]


def clamp(key: str, value: int | None) -> int | None:
    """Пусто → None, иначе в пределах 0…максимум поля."""
    if value is None:
        return None
    return max(0, min(limit_of(key), int(value)))


def course_position(start: date, today: date | None = None) -> tuple[int, int]:
    """Текущий месяц (1–3) и неделя (1–4) группы: 7 дней = неделя, 4 недели = месяц."""
    days = max(0, ((today or date.today()) - start).days)
    idx = min(MONTHS * WEEKS - 1, days // 7)
    return idx // WEEKS + 1, idx % WEEKS + 1


def _n(v):
    return v if isinstance(v, int) else 0


def week_total(w) -> int:
    return min(
        MAX["week"],
        _n(w.a1) + _n(w.a2) + _n(w.a3) + _n(w.h1) + _n(w.h2) + _n(w.h3) + _n(w.bonus) + _n(w.exam),
    )


def month_status(weeks: list, extra_passed: bool | None) -> tuple[bool, str]:
    """(месяц завершён, статус): progress / pass / passedExtra / extra / fail."""
    by_week = {w.week: w for w in weeks}
    done = all(by_week.get(i) is not None and by_week[i].exam is not None for i in range(1, WEEKS + 1))
    avg = round(sum(week_total(w) for w in weeks) / WEEKS, 1)
    if not done:
        return False, "progress"
    if avg >= PASS:
        return True, "pass"
    if avg >= EXTRA_MIN:
        return True, {True: "passedExtra", False: "fail"}.get(extra_passed, "extra")
    return True, "fail"
