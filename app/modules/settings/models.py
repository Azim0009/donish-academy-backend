"""Настройки платформы (SuperAdmin) — одна строка с JSON."""

from sqlalchemy import JSON
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, IdMixin, TimestampMixin

DEFAULTS = {
    "platformName": "Donish Academy",
    "defaultLanguage": "ru",
    "registrationOpen": True,
    "emailVerification": True,
    "maintenanceMode": False,
    "passwordMinLength": 8,
    "sessionDays": 14,
    "supportEmail": "support@donish.tj",
}


class PlatformSettings(IdMixin, TimestampMixin, Base):
    __tablename__ = "platform_settings"

    data: Mapped[dict] = mapped_column(JSON, default=dict)
