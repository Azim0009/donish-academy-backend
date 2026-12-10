"""AI-ментор: вопрос ученика → ответ AI.

Какой AI отвечает — решится после бэкенда (купят платный или сделают свой).
Подключается в одном месте: функция generate_answer(). Всё остальное уже работает:
лимит в день, журнал вопросов для ментора, выключатель и режим «только подсказки».
"""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.responses import ApiError
from app.modules.ai.models import AiQuestion
from app.modules.groups.models import Group
from app.modules.learning.models import Lesson
from app.modules.users.models import User

NOT_CONNECTED = "AI-помощник ещё не подключён. Задай этот вопрос своему ментору — он ответит в группе."


def system_prompt(hints_only: bool, lesson_title: str | None) -> str:
    """Инструкция для будущего AI: кто он и как отвечать."""
    rules = [
        "Ты — AI-ментор онлайн-академии Donish Academy (курс Fullstack + AI).",
        "Отвечай на языке ученика, коротко и понятно для новичка, с маленьким примером кода, если нужно.",
        "Отвечай только на вопросы про программирование и учёбу.",
    ]
    if hints_only:
        rules.append("Режим «только подсказки»: не давай готовое решение задания, объясни идею и следующий шаг.")
    if lesson_title:
        rules.append(f"Ученик сейчас проходит урок «{lesson_title}».")
    return "\n".join(rules)


async def generate_answer(question: str, hints_only: bool, lesson_title: str | None) -> str:
    """Здесь подключат настоящий AI: отправить system_prompt(...) и question, вернуть текст ответа.

    Пока AI не подключён — честный ответ-заглушка.
    """
    return NOT_CONNECTED


async def used_today(db: AsyncSession, student_id: uuid.UUID) -> int:
    since = datetime.now(UTC) - timedelta(hours=24)
    return await db.scalar(
        select(func.count()).where(AiQuestion.student_id == student_id, AiQuestion.created_at >= since)
    )


async def ask(db: AsyncSession, student: User, question: str, lesson_id: uuid.UUID | None) -> tuple[AiQuestion, int]:
    group = await db.get(Group, student.group_id) if student.group_id else None
    if student.role != "student" or group is None:
        raise ApiError(404, "ENTITY_NOT_FOUND", "Группа не найдена")
    if not group.ai_mentor:
        raise ApiError(403, "FORBIDDEN", "Ментор выключил AI-помощника для вашей группы")
    question = question.strip()
    if len(question) < 3:
        raise ApiError(400, "VALIDATION_ERROR", "Напишите вопрос")
    used = await used_today(db, student.id)
    limit = settings.ai_daily_limit
    if used >= limit:
        raise ApiError(429, "VALIDATION_ERROR",
                       f"Лимит {limit} вопросов в день. Задай вопрос ментору или продолжи завтра.")
    lesson = await db.get(Lesson, lesson_id) if lesson_id else None
    lesson_title = lesson.title if lesson else None
    answer = await generate_answer(question, group.ai_hints_only, lesson_title)
    row = AiQuestion(student_id=student.id, group_id=group.id, lesson_title=lesson_title,
                     question=question, answer=answer)
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return row, limit - used - 1


async def group_info(db: AsyncSession, group: Group) -> dict:
    """Для ментора: сколько вопросов за неделю, сколько учеников спрашивали, последние вопросы."""
    week = datetime.now(UTC) - timedelta(days=7)
    rows = list(
        (
            await db.execute(
                select(AiQuestion, User.name)
                .join(User, User.id == AiQuestion.student_id)
                .where(AiQuestion.group_id == group.id)
                .order_by(AiQuestion.created_at.desc())
                .limit(200)
            )
        ).all()
    )
    week_rows = [q for q, _ in rows if q.created_at >= week]
    return {
        "week_count": len(week_rows),
        "asked_students": len({q.student_id for q in week_rows}),
        "recent": [
            {"id": str(q.id), "studentId": str(q.student_id), "studentName": name, "groupId": str(group.id),
             "lessonTitle": q.lesson_title, "question": q.question, "at": q.created_at.isoformat()}
            for q, name in rows[:6]
        ],
    }
