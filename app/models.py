"""Все таблицы в одном месте — чтобы Alembic их видел.

Когда появляется новый модуль с models.py, его импорт добавляется сюда.
"""

from app.core.database import Base
from app.modules.branches.models import Branch
from app.modules.users.models import User, UserRole

__all__ = ["Base", "Branch", "User", "UserRole"]
