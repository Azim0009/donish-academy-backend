"""Запросы директоров к SuperAdmin («Запросы» в панели SuperAdmin).

Директор просит — SuperAdmin одобряет или отклоняет.
Сейчас директор может попросить удалить группу (groupDelete).
Перевод ученика, ментора и т.п. добавятся позже — таблица общая.

Филиал, автор и предмет запроса сохраняем текстом («снимок»):
после удаления группы запрос всё равно останется понятным.
"""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, IdMixin, TimestampMixin

# как CrossRequestType / CrossRequestStatus в models.ts фронтенда
REQUEST_TYPES = ("transfer", "courseAccess", "mentorMove", "newBranch", "groupDelete")
REQUEST_STATUSES = ("new", "approved", "rejected")


class CrossRequest(IdMixin, TimestampMixin, Base):
    __tablename__ = "requests"

    type: Mapped[str] = mapped_column(String(20), index=True)
    status: Mapped[str] = mapped_column(String(10), default="new", index=True)
    branch_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("branches.id", ondelete="SET NULL"), index=True
    )
    from_branch: Mapped[str] = mapped_column(String(150))
    to_branch: Mapped[str | None] = mapped_column(String(150))
    # о чём запрос: «Группа FS-05»
    subject: Mapped[str] = mapped_column(String(200))
    comment: Mapped[str] = mapped_column(String(500), default="")
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    created_by: Mapped[str] = mapped_column(String(120))
    # id того, о чём запрос (группа). Без внешнего ключа: группу удалят — запрос останется
    entity_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
