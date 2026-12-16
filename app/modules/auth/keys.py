"""Логин в одном виде («нормализация») — для поиска пользователя и для лимита попыток входа.

Один человек = один ключ, как бы ни записали логин:
  «+992 900 111 222», «900-111-222», «900111222» → «900111222» (ученик, последние 9 цифр телефона)
  «Azim», «azim@donish.tj»                    → «azim@donish.tj» (сотрудник, почта)
"""

import re

from app.core.config import settings
from app.modules.users.models import User


def login_key(raw: str) -> str:
    raw = raw.strip().lower()
    if not re.search(r"[a-zа-я@]", raw, re.IGNORECASE):  # нет букв и @ — это телефон ученика
        return re.sub(r"\D", "", raw)[-9:]
    return raw if "@" in raw else f"{raw}@{settings.staff_email_domain}"


def is_phone_key(key: str) -> bool:
    return "@" not in key


def user_login_key(user: User) -> str:
    """Ключ, под которым этот человек входит: ученик — телефон, сотрудник — почта."""
    if user.role == "student":
        return login_key(user.phone or "")
    return login_key(user.email or "")
