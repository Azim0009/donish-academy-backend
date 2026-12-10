"""/ai/ask — ученик спрашивает AI-ментора."""

import uuid

from fastapi import APIRouter
from pydantic import Field

from app.core.deps import DB, CurrentUser
from app.core.responses import CamelModel, Envelope, ok
from app.modules.ai import service as s

router = APIRouter(prefix="/ai", tags=["AI-ментор"])


class AskIn(CamelModel):
    question: str = Field(max_length=1000)
    lesson_id: uuid.UUID | None = None


@router.post("/ask", response_model=Envelope[dict])
async def ask(data: AskIn, user: CurrentUser, db: DB):
    row, left = await s.ask(db, user, data.question, data.lesson_id)
    return ok({
        "answer": {"id": str(row.id), "role": "assistant", "text": row.answer, "at": row.created_at.isoformat()},
        "left": left,
    })
