"""Пароль длиннее 72 байт (предел bcrypt) — понятная ошибка 422, а не 500."""

from tests.conftest import PASSWORD, bearer, login, make_user

API = "/api/v1"

LONG_ASCII = "a1" * 36 + "x"  # 73 байта
LONG_RUSSIAN = "п" * 37 + "1"  # 75 байт: русская буква = 2 байта
EDGE_OK = "a1" * 36  # ровно 72 байта


async def _change(client, token: str, new_password: str):
    return await client.patch(
        f"{API}/users/me/password",
        json={"current": PASSWORD, "password": new_password},
        headers=bearer(token),
    )


async def test_too_long_password_is_422_not_500(client):
    await make_user()
    token = (await login(client, "director")).json()["data"]["accessToken"]
    for bad in (LONG_ASCII, LONG_RUSSIAN):
        res = await _change(client, token, bad)
        assert res.status_code == 422
        assert "password" in res.json()["error"]["fields"]


async def test_password_of_72_bytes_is_accepted(client):
    await make_user()
    token = (await login(client, "director")).json()["data"]["accessToken"]
    res = await _change(client, token, EDGE_OK)
    assert res.status_code == 200
    assert (await login(client, "director", EDGE_OK)).status_code == 200


async def test_login_with_too_long_password_is_401(client):
    await make_user()
    res = await login(client, "director", LONG_ASCII)
    assert res.status_code == 401
