"""Укрепление API: поиск без «%», лимит длины картинок, лог неудачных входов и 403."""

import logging

import pytest
from pydantic import ValidationError
from sqlalchemy import select

from app.core.database import SessionLocal
from app.core.search import like_pattern
from app.core.storage import IMAGE_FIELD_MAX
from app.modules.branches.schemas import BranchIn, DirectorIn
from app.modules.payments.schemas import PaymentIn
from app.modules.users.models import User
from tests.conftest import PASSWORD, bearer, login, make_user

API = "/api/v1"


# ---------- поиск ----------
def test_like_pattern_escapes_wildcards():
    assert like_pattern("  abc ") == "%abc%"
    assert like_pattern("100%") == "%100\\%%"
    assert like_pattern("a_b") == "%a\\_b%"
    assert like_pattern("a\\b") == "%a\\\\b%"


async def test_search_percent_does_not_match_everything():
    await make_user()
    async with SessionLocal() as db:
        everything = (await db.execute(select(User).where(User.name.ilike("%%%")))).scalars().all()
        escaped = (await db.execute(select(User).where(User.name.ilike(like_pattern("%"))))).scalars().all()
        normal = (await db.execute(select(User).where(User.name.ilike(like_pattern("тес"))))).scalars().all()
    assert len(everything) == 1  # без экранирования «%» находит всех
    assert escaped == []  # с экранированием — только имена с настоящим «%»
    assert len(normal) == 1  # обычный поиск работает


# ---------- длина картинок ----------
TOO_LONG = "data:image/png;base64," + "A" * IMAGE_FIELD_MAX


def test_check_photo_too_long_is_rejected():
    base = {"studentId": "00000000-0000-0000-0000-000000000001", "month": "2026-12", "amount": 600, "method": "cash"}
    PaymentIn.model_validate(base)  # без фото — можно
    with pytest.raises(ValidationError):
        PaymentIn.model_validate({**base, "checkPhoto": TOO_LONG})


def test_branch_photo_and_passports_too_long_are_rejected():
    branch = {"name": "Тест", "address": "Адрес 1", "phone": "+992900000000", "email": "a@b.tj"}
    with pytest.raises(ValidationError):
        BranchIn.model_validate({**branch, "photoUrl": TOO_LONG})
    director = {
        "name": "Иван Иванов", "firstName": "Иван", "lastName": "Иванов", "phone": "+992900000000",
        "passportFront": "data:image/png;base64,AAAA", "passportBack": "data:image/png;base64,AAAA",
        "login": "ivan", "password": "password1",
    }
    DirectorIn.model_validate(director)
    with pytest.raises(ValidationError):
        DirectorIn.model_validate({**director, "passportFront": TOO_LONG})


# ---------- журнал ----------
async def test_failed_login_is_logged_without_password(client, caplog):
    await make_user()
    with caplog.at_level(logging.WARNING, logger="app.auth"):
        res = await login(client, "director", "wrong-password-123")
    assert res.status_code == 401
    text = " ".join(r.getMessage() for r in caplog.records)
    assert "director" in text
    assert "wrong-password-123" not in text


async def test_forbidden_is_logged(client, caplog):
    await make_user(email="mentor@donish.tj", role="mentor")
    token = (await login(client, "mentor")).json()["data"]["accessToken"]
    with caplog.at_level(logging.WARNING, logger="app"):
        res = await client.get(f"{API}/_test/director-only", headers=bearer(token))
    assert res.status_code == 403
    text = " ".join(r.getMessage() for r in caplog.records)
    assert "403 GET /api/v1/_test/director-only" in text
    assert PASSWORD not in text
