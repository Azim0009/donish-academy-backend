"""Задача 3.1 — филиалы (раздел SuperAdmin)."""

import base64

from tests.conftest import bearer, login, make_branch, make_user

URL = "/api/v1/superadmin/branches"
# маленькая настоящая PNG-картинка 1×1
PNG = "data:image/png;base64," + base64.b64encode(
    bytes.fromhex(
        "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
        "1f15c4890000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082"
    )
).decode()

BRANCH = {
    "name": "Худжанд",
    "status": "draft",
    "address": "ул. Ленина, 1",
    "phone": "+992 92 000 00 00",
    "email": "khujand@donish.tj",
    "timeZone": "Asia/Dushanbe",
    "description": "Второй филиал",
    "photoUrl": None,
    "features": ["courses", "groups"],
}


async def super_admin(client) -> dict:
    await make_user("superadmin@donish.tj", "super_admin")
    res = await login(client, "superadmin")
    return bearer(res.json()["data"]["accessToken"])


async def test_only_super_admin(client):
    branch = await make_branch()
    await make_user("director@donish.tj", "director", branch=branch)
    token = (await login(client, "director")).json()["data"]["accessToken"]
    res = await client.get(URL, headers=bearer(token))
    assert res.status_code == 403
    assert res.json()["error"]["code"] == "FORBIDDEN"


async def test_create_list_and_counts(client):
    h = await super_admin(client)
    res = await client.post(URL, json=BRANCH, headers=h)
    assert res.status_code == 201, res.text
    branch = res.json()["data"]
    assert branch["name"] == "Худжанд"
    assert branch["timeZone"] == "Asia/Dushanbe"
    assert branch["studentsCount"] == 0
    assert branch["directorName"] is None

    res = await client.get(URL, params={"search": "худж"}, headers=h)
    assert [b["name"] for b in res.json()["data"]] == ["Худжанд"]
    res = await client.get(URL, params={"status": "active"}, headers=h)
    assert res.json()["data"] == []


async def test_validation(client):
    h = await super_admin(client)
    bad = {**BRANCH, "name": "<b>x</b>", "phone": "12"}
    res = await client.post(URL, json=bad, headers=h)
    assert res.status_code == 422
    fields = res.json()["error"]["fields"]
    assert {"name", "phone"} <= set(fields)


async def test_update_status_and_photo(client):
    h = await super_admin(client)
    branch = (await client.post(URL, json=BRANCH, headers=h)).json()["data"]

    res = await client.put(
        f"{URL}/{branch['id']}", json={**BRANCH, "name": "Худжанд-1", "photoUrl": PNG}, headers=h
    )
    data = res.json()["data"]
    assert data["name"] == "Худжанд-1"
    assert data["photoUrl"].startswith("/api/v1/files/branches/")
    # фото открывается по ссылке
    assert (await client.get(data["photoUrl"])).status_code == 200

    # повторное сохранение со старой ссылкой — фото остаётся
    res = await client.put(f"{URL}/{branch['id']}", json={**BRANCH, "photoUrl": data["photoUrl"]}, headers=h)
    assert res.json()["data"]["photoUrl"] == data["photoUrl"]

    res = await client.patch(f"{URL}/{branch['id']}/status", json={"status": "active"}, headers=h)
    assert res.json()["data"]["status"] == "active"


async def test_not_found(client):
    h = await super_admin(client)
    res = await client.get(f"{URL}/00000000-0000-0000-0000-000000000000", headers=h)
    assert res.status_code == 404
    assert res.json()["error"]["code"] == "ENTITY_NOT_FOUND"


async def test_assign_director_then_he_logs_in(client):
    h = await super_admin(client)
    branch = (await client.post(URL, json=BRANCH, headers=h)).json()["data"]
    body = {
        "name": "Фаридун Рахимов",
        "firstName": "Фаридун",
        "lastName": "Рахимов",
        "phone": "+992 93 111 11 11",
        "passportFront": PNG,
        "passportBack": PNG,
        "login": "faridun.rakhimov",
        "password": "secret123",
        "roles": ["director", "mentor", "super_admin"],
    }
    res = await client.post(f"{URL}/{branch['id']}/directors", json=body, headers=h)
    assert res.status_code == 201, res.text
    director = res.json()["data"]
    assert director["email"] == "faridun.rakhimov@donish.tj"
    # super_admin выдать нельзя — отброшен
    assert director["roles"] == ["director", "mentor"]
    assert "passportFront" not in director

    # тот же логин второй раз — занят
    res = await client.post(f"{URL}/{branch['id']}/directors", json=body, headers=h)
    assert res.json()["error"]["code"] == "EMAIL_ALREADY_EXISTS"

    # директор виден в филиале и в списке директоров
    detail = (await client.get(f"{URL}/{branch['id']}", headers=h)).json()["data"]
    assert detail["branch"]["directorName"] == "Фаридун Рахимов"
    assert [d["name"] for d in detail["directors"]] == ["Фаридун Рахимов"]
    res = await client.get("/api/v1/superadmin/directors", params={"search": "худжанд"}, headers=h)
    assert len(res.json()["data"]) == 1

    # и может войти
    res = await login(client, "faridun.rakhimov", "secret123")
    assert res.status_code == 200
    assert res.json()["data"]["user"]["branchId"] == branch["id"]


async def test_director_passport_required(client):
    h = await super_admin(client)
    branch = (await client.post(URL, json=BRANCH, headers=h)).json()["data"]
    body = {
        "name": "Али Валиев",
        "firstName": "Али",
        "lastName": "Валиев",
        "phone": "+992 93 111 11 11",
        "passportFront": "data:text/plain;base64,aGVsbG8=",
        "passportBack": PNG,
        "login": "ali.valiev",
        "password": "secret123",
    }
    res = await client.post(f"{URL}/{branch['id']}/directors", json=body, headers=h)
    assert res.status_code == 422
    assert "passportFront" in res.json()["error"]["fields"]


async def test_branch_point_on_map(client):
    """Точка филиала на карте: широта и долгота сохраняются вместе."""
    h = await super_admin(client)
    res = await client.post(URL, json={**BRANCH, "latitude": 40.28, "longitude": 69.63}, headers=h)
    assert res.status_code == 201, res.text
    assert (res.json()["data"]["latitude"], res.json()["data"]["longitude"]) == (40.28, 69.63)
    # только одна координата — ошибка
    res = await client.post(URL, json={**BRANCH, "email": "k2@donish.tj", "latitude": 40.28}, headers=h)
    assert res.status_code == 422
