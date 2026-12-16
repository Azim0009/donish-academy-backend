"""Этап 2: ответ API, вход, токены, роли, защита."""

import uuid

import pytest

from app.core.config import settings
from app.core.deps import ensure_branch
from app.core.responses import ApiError
from tests.conftest import PASSWORD, bearer, login, make_branch, make_user

API = "/api/v1"


# ---------- 1. Ответ API и ошибки ----------
async def test_validation_error_has_fields(client):
    res = await client.post(f"{API}/auth/login", json={})
    body = res.json()
    assert res.status_code == 422
    assert body["data"] is None and body["meta"] is None
    assert body["error"]["code"] == "VALIDATION_ERROR"
    assert set(body["error"]["fields"]) == {"login", "password"}


async def test_unknown_address_is_404_in_envelope(client):
    res = await client.get(f"{API}/no-such-page")
    assert res.status_code == 404
    assert res.json()["error"]["code"] == "ENTITY_NOT_FOUND"


# ---------- 2. Вход и токены ----------
async def test_staff_login_by_login_and_by_email(client):
    await make_user("director@donish.tj", "director", branch=await make_branch())
    for value in ("director", "director@donish.tj", "  DIRECTOR  "):
        res = await login(client, value)
        assert res.status_code == 200, value
        data = res.json()["data"]
        assert data["accessToken"]
        assert data["user"]["role"] == "director"
        assert data["user"]["branchName"] == "Душанбе"
        assert "password_hash" not in data["user"] and "passwordHash" not in data["user"]
    assert "refresh_token" in res.cookies


async def test_student_login_by_phone(client):
    await make_user(None, "student", phone="+992 900 00 00 01")
    res = await login(client, "900-00-00-01")
    assert res.status_code == 200
    assert res.json()["data"]["user"]["role"] == "student"


async def test_wrong_password(client):
    await make_user()
    res = await login(client, "director", "wrong-pass1")
    assert res.status_code == 401
    assert res.json()["error"]["code"] == "UNAUTHORIZED"


async def test_me_needs_token(client):
    assert (await client.get(f"{API}/users/me")).status_code == 401
    await make_user()
    token = (await login(client, "director")).json()["data"]["accessToken"]
    res = await client.get(f"{API}/users/me", headers=bearer(token))
    assert res.status_code == 200
    assert res.json()["data"]["email"] == "director@donish.tj"


async def test_refresh_gives_new_token_and_old_refresh_stops_working(client):
    await make_user()
    await login(client, "director")
    old_cookie = client.cookies.get("refresh_token")
    res = await client.post(f"{API}/auth/refresh")
    assert res.status_code == 200
    assert res.json()["data"]["accessToken"]
    # старым refresh больше нельзя (ротация)
    client.cookies.clear()
    old = {"Cookie": f"refresh_token={old_cookie}"}
    assert (await client.post(f"{API}/auth/refresh", headers=old)).status_code == 401


async def test_logout_kills_access_and_refresh(client):
    await make_user()
    token = (await login(client, "director")).json()["data"]["accessToken"]
    cookie = client.cookies.get("refresh_token")
    assert (await client.post(f"{API}/auth/logout", headers=bearer(token))).status_code == 200
    assert (await client.get(f"{API}/users/me", headers=bearer(token))).status_code == 401
    client.cookies.clear()
    old = {"Cookie": f"refresh_token={cookie}"}
    assert (await client.post(f"{API}/auth/refresh", headers=old)).status_code == 401


async def test_self_register_is_disabled(client):
    """Ученики создаются только администратором — самостоятельной регистрации нет."""
    body = {"name": "Али Валиев", "email": "ali@mail.tj", "password": "password1"}
    res = await client.post(f"{API}/auth/register", json=body)
    assert res.status_code in (404, 405)


async def test_forgot_and_reset_password(client, caplog, monkeypatch):
    await make_user()
    # ссылка пишется в лог только при разработке (APP_ENV=dev)
    monkeypatch.setattr(settings, "app_env", "dev")
    assert (
        await client.post(f"{API}/auth/forgot-password", json={"email": "nobody@mail.tj"})
    ).status_code == 200
    with caplog.at_level("WARNING", logger="app.auth"):
        await client.post(f"{API}/auth/forgot-password", json={"email": "director@donish.tj"})
    token = caplog.text.split("/reset-password/")[1].split()[0]
    res = await client.post(
        f"{API}/auth/reset-password", json={"token": token, "password": "newpass123"}
    )
    assert res.status_code == 200
    assert (await login(client, "director", "newpass123")).status_code == 200
    # ссылка одноразовая
    again = await client.post(
        f"{API}/auth/reset-password", json={"token": token, "password": "other12345"}
    )
    assert again.status_code == 400


async def test_reset_link_not_logged_on_server(client, caplog, monkeypatch):
    """На сервере ссылка сброса пароля в лог не попадает: по ней можно войти в аккаунт."""
    await make_user()
    monkeypatch.setattr(settings, "app_env", "production")
    with caplog.at_level("WARNING", logger="app.auth"):
        await client.post(f"{API}/auth/forgot-password", json={"email": "director@donish.tj"})
    assert "/reset-password/" not in caplog.text


def test_server_refuses_dev_settings():
    """На сервере с секретом из репозитория бэкенд не запускается."""
    from app.core.config import DEV_JWT_SECRET, Settings

    with pytest.raises(ValueError, match="JWT_SECRET"):
        Settings(app_env="production", jwt_secret=DEV_JWT_SECRET, cookie_secure=True, postgres_password="strong-pass")
    ok = Settings(app_env="production", jwt_secret="x" * 48, cookie_secure=True, postgres_password="strong-pass")
    assert ok.app_env == "production"


# ---------- 3. Роли и права ----------
async def test_mentor_cannot_open_director_page(client):
    await make_user("mentor@donish.tj", "mentor")
    token = (await login(client, "mentor")).json()["data"]["accessToken"]
    res = await client.get(f"{API}/_test/director-only", headers=bearer(token))
    assert res.status_code == 403
    assert res.json()["error"]["code"] == "FORBIDDEN"


async def test_multi_role_opens_both(client):
    await make_user("director.mentor@donish.tj", "director", extra_roles=("mentor",))
    data = (await login(client, "director.mentor")).json()["data"]
    assert data["user"]["roles"] == ["director", "mentor"]
    for page in ("director-only", "mentor-only"):
        res = await client.get(f"{API}/_test/{page}", headers=bearer(data["accessToken"]))
        assert res.status_code == 200, page


async def test_branch_access():
    a, b = uuid.uuid4(), uuid.uuid4()

    class U:
        role = "director"
        branch_id = a

    ensure_branch(U(), a)
    with pytest.raises(ApiError) as exc:
        ensure_branch(U(), b)
    assert exc.value.code == "BRANCH_ACCESS_DENIED"
    U.role = "super_admin"
    ensure_branch(U(), b)


# ---------- 4. Защита ----------
async def test_five_wrong_passwords_block_login(client):
    await make_user()
    for _ in range(5):
        assert (await login(client, "director", "wrong-pass1")).status_code == 401
    res = await login(client, "director", PASSWORD)
    assert res.status_code == 429
    assert res.json()["error"]["code"] == "TOO_MANY_REQUESTS"


async def test_blocked_account(client):
    await make_user(blocked=True)
    res = await login(client, "director")
    assert res.status_code == 403
    assert res.json()["error"]["code"] == "ACCOUNT_BLOCKED"


async def test_cors_allows_frontend_only(client):
    headers = {"Origin": "http://localhost:5173", "Access-Control-Request-Method": "POST"}
    res = await client.options(f"{API}/auth/login", headers=headers)
    assert res.headers.get("access-control-allow-origin") == "http://localhost:5173"
    bad = {"Origin": "http://evil.example", "Access-Control-Request-Method": "POST"}
    res = await client.options(f"{API}/auth/login", headers=bad)
    assert "access-control-allow-origin" not in res.headers


# ---------- Смена почты и пароля ----------
async def test_change_email_needs_current_password(client):
    await make_user()
    token = (await login(client, "director")).json()["data"]["accessToken"]
    res = await client.patch(
        f"{API}/users/me", json={"email": "boss@donish.tj"}, headers=bearer(token)
    )
    assert res.status_code == 422
    assert "currentPassword" in res.json()["error"]["fields"]
    res = await client.patch(
        f"{API}/users/me",
        json={"email": "boss@donish.tj", "currentPassword": PASSWORD},
        headers=bearer(token),
    )
    assert res.status_code == 200
    assert (await login(client, "boss")).status_code == 200


async def test_change_password_logs_out_other_devices(client):
    await make_user()
    other_device = (await login(client, "director")).json()["data"]["accessToken"]
    this_device = (await login(client, "director")).json()["data"]["accessToken"]
    wrong = await client.patch(
        f"{API}/users/me/password",
        json={"current": "wrong-pass1", "password": "newpass123"},
        headers=bearer(this_device),
    )
    assert wrong.status_code == 422
    res = await client.patch(
        f"{API}/users/me/password",
        json={"current": PASSWORD, "password": "newpass123"},
        headers=bearer(this_device),
    )
    assert res.status_code == 200
    new_token = res.json()["data"]["accessToken"]
    assert (await client.get(f"{API}/users/me", headers=bearer(other_device))).status_code == 401
    assert (await client.get(f"{API}/users/me", headers=bearer(new_token))).status_code == 200
    assert (await login(client, "director", "newpass123")).status_code == 200


async def test_me_branch_features(client):
    """Функции филиала: не заданы → null (всё включено), заданы → список."""
    from app.core.database import SessionLocal
    from app.modules.branches.models import Branch

    branch = await make_branch()
    await make_user("director@donish.tj", "director", branch=branch)
    token = (await login(client, "director")).json()["data"]["accessToken"]
    me = (await client.get("/api/v1/users/me", headers=bearer(token))).json()["data"]
    assert me["branchFeatures"] is None

    async with SessionLocal() as db:
        b = await db.get(Branch, branch.id)
        b.features = ["courses", "groups"]
        await db.commit()
    me = (await client.get("/api/v1/users/me", headers=bearer(token))).json()["data"]
    assert me["branchFeatures"] == ["courses", "groups"]
