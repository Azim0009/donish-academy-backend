"""Правила этапа 5: работы учеников и журнал баллов."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.search import like_pattern
from app.core.responses import ApiError
from app.modules.assessment import scoring
from app.modules.assessment.models import SCORE_FIELDS, ExtraExam, Submission, WeekScore
from app.modules.assessment.schemas import (
    ExtraExamOut,
    GroupScoresOut,
    MonthScores,
    ScoreGroup,
    ScoreStudent,
    SubmissionOut,
    WeekScoreIn,
    WeekScoreOut,
)
from app.modules.audit import service as audit
from app.modules.notifications.service import notify
from app.modules.groups.models import Group
from app.modules.learning.models import CourseModule, Lesson, Track
from app.modules.users.models import User


# ---------- Работы ----------
async def submit(db: AsyncSession, student: User, lesson: Lesson, code: dict) -> Submission:
    if student.role != "student":
        raise ApiError(403, "FORBIDDEN", "Отправлять задания может только ученик")
    if student.group_id is None:
        raise ApiError(409, "CONFLICT", "Вы пока не в группе — работу некому проверить")
    previous = list(
        (
            await db.execute(
                select(Submission).where(Submission.user_id == student.id, Submission.lesson_id == lesson.id)
            )
        ).scalars()
    )
    if any(x.status == "passed" for x in previous):
        raise ApiError(409, "CONFLICT", "Это задание уже принято")
    if any(x.status == "pending" for x in previous):
        raise ApiError(409, "CONFLICT", "Предыдущая работа ещё на проверке")
    sub = Submission(
        user_id=student.id,
        lesson_id=lesson.id,
        group_id=student.group_id,
        code=code,
        status="pending",
        attempt=len(previous) + 1,
    )
    db.add(sub)
    await db.flush()  # нужен id работы для ссылки
    group = await db.get(Group, student.group_id)
    if group is not None and group.mentor_id:
        again = " (исправленная)" if sub.attempt > 1 else ""
        notify(db, group.mentor_id, f"Новая работа на проверку{again}", f"{student.name} · {lesson.title}",
               link=f"/mentor/submissions/{sub.id}")
    await db.commit()
    await db.refresh(sub)
    return sub


async def submissions_out(db: AsyncSession, subs: list[Submission]) -> list[SubmissionOut]:
    out = []
    for x in subs:
        student = await db.get(User, x.user_id)
        lesson = await db.get(Lesson, x.lesson_id)
        module = await db.get(CourseModule, lesson.module_id)
        group = await db.get(Group, x.group_id) if x.group_id else None
        out.append(
            SubmissionOut(
                id=x.id,
                user_id=x.user_id,
                student_name=student.name if student else "—",
                group_name=group.name if group else "",
                exercise_id=str(lesson.id),
                exercise_title=(lesson.exercise or {}).get("title") or lesson.title,
                lesson_title=lesson.title,
                module_title=module.title,
                code=x.code,
                status=x.status,
                submitted_at=x.created_at,
                feedback=x.feedback,
                attempt=x.attempt,
            )
        )
    return out


async def mentor_submissions(
    db: AsyncSession, group_ids: list[uuid.UUID], status: str | None = None, search: str | None = None
) -> list[Submission]:
    """Работы учеников групп ментора: сначала новые."""
    if not group_ids:
        return []
    query = select(Submission).where(Submission.group_id.in_(group_ids)).order_by(Submission.created_at.desc())
    if status and status != "all":
        query = query.where(Submission.status == status)
    if search:
        like = like_pattern(search)
        query = (
            query.join(User, User.id == Submission.user_id)
            .join(Lesson, Lesson.id == Submission.lesson_id)
            .where(or_(User.name.ilike(like), Lesson.title.ilike(like)))
        )
    return list((await db.execute(query)).scalars())


async def pending_by_group(db: AsyncSession, group_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
    if not group_ids:
        return {}
    rows = await db.execute(
        select(Submission.group_id, func.count())
        .where(Submission.group_id.in_(group_ids), Submission.status == "pending")
        .group_by(Submission.group_id)
    )
    return dict(rows.all())


async def get_for_mentor(db: AsyncSession, group_ids: list[uuid.UUID], submission_id: uuid.UUID) -> Submission:
    sub = await db.get(Submission, submission_id)
    if sub is None or sub.group_id not in group_ids:
        raise ApiError(404, "ENTITY_NOT_FOUND", "Работа не найдена")
    return sub


async def review(db: AsyncSession, mentor: User, sub: Submission, status: str, feedback: str) -> Submission:
    if sub.status != "pending":
        raise ApiError(409, "CONFLICT", "Работа уже проверена")
    if status == "failed" and not feedback.strip():
        raise ApiError(400, "VALIDATION_ERROR", "Напишите ученику, что исправить")
    sub.status = status
    sub.feedback = feedback.strip() or None
    sub.reviewed_by_id = mentor.id
    sub.reviewed_at = datetime.now(UTC)
    lesson = await db.get(Lesson, sub.lesson_id)
    if status == "passed":
        notify(db, sub.user_id, "Задание принято", f"{mentor.name}: «{lesson.title}» — принято",
               kind="success", link=f"/student/lessons/{lesson.id}")
    else:
        notify(db, sub.user_id, "Задание нужно исправить", f"{mentor.name}: {sub.feedback}",
               kind="warning", link=f"/student/lessons/{lesson.id}")
    await db.commit()
    await db.refresh(sub)
    return sub


# ---------- Баллы ----------
def week_out(w: WeekScore) -> WeekScoreOut:
    return WeekScoreOut(
        student_id=w.student_id, month=w.month, week=w.week,
        **{k: getattr(w, k) for k in SCORE_FIELDS}, updated_at=w.updated_at,
    )


def extra_out(e: ExtraExam) -> ExtraExamOut:
    return ExtraExamOut(student_id=e.student_id, month=e.month, passed=e.passed)


async def group_students(db: AsyncSession, group: Group) -> list[User]:
    rows = await db.execute(
        select(User).where(User.group_id == group.id, User.role == "student").order_by(User.name)
    )
    return list(rows.scalars())


async def _weeks(db: AsyncSession, student_ids: list[uuid.UUID], month: int) -> list[WeekScore]:
    if not student_ids:
        return []
    rows = await db.execute(
        select(WeekScore).where(WeekScore.student_id.in_(student_ids), WeekScore.month == month)
    )
    return list(rows.scalars())


async def _extras(db: AsyncSession, student_ids: list[uuid.UUID], month: int) -> list[ExtraExam]:
    if not student_ids:
        return []
    rows = await db.execute(
        select(ExtraExam).where(ExtraExam.student_id.in_(student_ids), ExtraExam.month == month)
    )
    return list(rows.scalars())


async def group_scores(db: AsyncSession, group: Group, month: int | None) -> GroupScoresOut:
    current_month, current_week = scoring.course_position(group.start_date)
    month = month or current_month
    if month < 1 or month > current_month:
        raise ApiError(400, "VALIDATION_ERROR", "Этот месяц ещё не начался")
    students = await group_students(db, group)
    ids = [s.id for s in students]
    track = await db.get(Track, group.track_id)
    return GroupScoresOut(
        group=ScoreGroup(id=group.id, name=group.name, track_title=track.title if track else "", schedule=group.schedule),
        month=month,
        current_month=current_month,
        current_week=current_week,
        students=[ScoreStudent(id=s.id, name=s.name, phone=s.phone or "", is_blocked=s.is_blocked) for s in students],
        weeks=[week_out(w) for w in await _weeks(db, ids, month)],
        extra=[extra_out(e) for e in await _extras(db, ids, month)],
    )


async def save_week(db: AsyncSession, mentor: User, group: Group, data: WeekScoreIn) -> WeekScore:
    current_month, _ = scoring.course_position(group.start_date)
    if data.month > current_month:
        raise ApiError(400, "VALIDATION_ERROR", "Неверный месяц или неделя")
    row = await db.scalar(
        select(WeekScore).where(
            WeekScore.student_id == data.student_id, WeekScore.month == data.month, WeekScore.week == data.week
        )
    )
    if row is None:
        row = WeekScore(student_id=data.student_id, month=data.month, week=data.week)
        db.add(row)
    for k in SCORE_FIELDS:
        setattr(row, k, scoring.clamp(k, getattr(data, k)))
    row.updated_at = datetime.now(UTC)
    await db.commit()
    await db.refresh(row)
    return row


async def set_extra(db: AsyncSession, mentor: User, student: User, month: int, passed: bool | None) -> None:
    weeks = await _weeks(db, [student.id], month)
    row = await db.scalar(select(ExtraExam).where(ExtraExam.student_id == student.id, ExtraExam.month == month))
    if passed is not None:
        done, status = scoring.month_status(weeks, None)
        if not done or status != "extra":
            raise ApiError(400, "VALIDATION_ERROR", "Доп. экзамен только для итога 75–79")
        if row is None:
            db.add(ExtraExam(student_id=student.id, month=month, passed=passed))
        else:
            row.passed = passed
        word = "сдал" if passed else "не сдал"
        audit.record(db, mentor, "Update", "Score", f"{student.name}: доп. экзамен месяца {month} — {word}",
                     branch=mentor.branch, entity_id=student.id)
    elif row is not None:
        await db.delete(row)
    await db.commit()


async def my_scores(db: AsyncSession, student: User, group: Group) -> tuple[int, int, list[MonthScores]]:
    current_month, current_week = scoring.course_position(group.start_date)
    months = []
    for m in range(1, current_month + 1):
        by_week = {w.week: w for w in await _weeks(db, [student.id], m)}
        extras = await _extras(db, [student.id], m)
        months.append(
            MonthScores(
                month=m,
                weeks=[week_out(by_week[i]) if i in by_week else None for i in range(1, scoring.WEEKS + 1)],
                extra=extra_out(extras[0]) if extras else None,
            )
        )
    return current_month, current_week, months
