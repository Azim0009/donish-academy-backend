"""Журнал аудита: кто, что, когда и с какого IP сделал.

Имя, роль и филиал сохраняем текстом («снимок»): если человека или филиал
потом удалят, запись в журнале всё равно останется понятной.
"""

import uuid

from sqlalchemy import ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, IdMixin, TimestampMixin

# как AuditAction в models.ts фронтенда
AUDIT_ACTIONS = ("Create", "Update", "Delete", "AssignRole", "Login", "ChangeStatus", "Block")


class AuditLog(IdMixin, TimestampMixin, Base):
    __tablename__ = "audit_logs"
    # список журнала всегда «сначала новые»
    __table_args__ = (Index("ix_audit_logs_created_at", "created_at"),)

    # кто сделал (если его удалят — ссылка станет пустой, имя останется)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    actor_name: Mapped[str] = mapped_column(String(120))
    actor_role: Mapped[str] = mapped_column(String(20))
    # какой филиал затронут
    branch_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("branches.id", ondelete="SET NULL"), index=True
    )
    branch_name: Mapped[str | None] = mapped_column(String(150))
    action: Mapped[str] = mapped_column(String(20), index=True)
    # что затронуто: "User", "Branch" и id записи
    entity_type: Mapped[str] = mapped_column(String(40))
    entity_id: Mapped[uuid.UUID | None] = mapped_column()
    description: Mapped[str] = mapped_column(String(500))
    ip_address: Mapped[str] = mapped_column(String(45), default="")
