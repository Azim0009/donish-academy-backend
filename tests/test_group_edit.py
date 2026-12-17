"""Группа: директор меняет название и ментора, удаляет через запрос SuperAdmin.
Ментор наполняет уроки курса своей группы."""

from tests.conftest import bearer, login, make_user
from tests.test_groups import G, staff, world

R = "/api/v1/superadmin/requests"


async def superadmin(client):
    return bearer((await login(client, "superadmin")).json()["data"]["accessToken"])


async def new_group(client, hd, mentor):
    res = await client.post(G, json={"name": "FS-01", "mentorId": str(mentor.id)}, headers=hd)
    return res.json()["data"]


async def test_rename_and_change_mentor(client):
    c, branch, hd, mentor, hm = await world(client)
    group = await new_group(client, hd, mentor)
    other, h2 = await staff(client, "mentor2@donish.tj", "mentor", branch)

    res = await client.patch(f"{G}/{group['id']}", json={"name": "FS-01 вечер", "mentorId": str(other.id)}, headers=hd)
    assert res.status_code == 200, res.text
    data = res.json()["data"]
    assert data["name"] == "FS-01 вечер"
    assert data["mentorId"] == str(other.id)
    # курс и формат не тронуты
    assert data["trackId"] == group["trackId"]
    assert data["format"] == group["format"]

    # группа ушла от старого ментора к новому
    assert (await client.get("/api/v1/mentor/groups", headers=hm)).json()["data"] == []
    assert [g["name"] for g in (await client.get("/api/v1/mentor/groups", headers=h2)).json()["data"]] == ["FS-01 вечер"]

    # курс поменять нельзя: поле просто не меняется
    res = await client.patch(f"{G}/{group['id']}", json={"trackId": "00000000-0000-0000-0000-000000000000"}, headers=hd)
    assert res.json()["data"]["trackId"] == group["trackId"]


async def test_delete_group_only_with_superadmin(client):
    c, branch, hd, mentor, hm = await world(client)
    group = await new_group(client, hd, mentor)
    url = f"{G}/{group['id']}/delete-request"

    res = await client.post(url, json={"comment": "Набор не состоялся"}, headers=hd)
    assert res.status_code == 200, res.text
    assert res.json()["data"]["deleteRequested"] is True
    # второй раз — нельзя
    assert (await client.post(url, json={}, headers=hd)).status_code == 409

    hs = await superadmin(client)
    reqs = (await client.get(R, params={"status": "new"}, headers=hs)).json()["data"]
    assert len(reqs) == 1
    assert reqs[0]["type"] == "groupDelete"
    assert reqs[0]["subject"] == "Группа FS-01"
    assert reqs[0]["comment"] == "Набор не состоялся"

    # директор не может сам решить
    assert (await client.patch(f"{R}/{reqs[0]['id']}/status", json={"status": "approved"}, headers=hd)).status_code == 403

    res = await client.patch(f"{R}/{reqs[0]['id']}/status", json={"status": "approved"}, headers=hs)
    assert res.status_code == 200, res.text
    assert res.json()["data"]["status"] == "approved"
    assert (await client.get(f"{G}/{group['id']}", headers=hd)).status_code == 404
    # решение повторно не принимается
    assert (await client.patch(f"{R}/{reqs[0]['id']}/status", json={"status": "rejected"}, headers=hs)).status_code == 409


async def test_reject_keeps_group_and_group_with_students_not_deleted(client):
    c, branch, hd, mentor, hm = await world(client)
    group = await new_group(client, hd, mentor)
    url = f"{G}/{group['id']}/delete-request"
    await client.post(url, json={}, headers=hd)

    hs = await superadmin(client)
    notes = (await client.get("/api/v1/notifications", headers=hs)).json()["data"]
    assert notes[0]["title"] == "Запрос на удаление группы"
    [req] = (await client.get(R, headers=hs)).json()["data"]
    await client.patch(f"{R}/{req['id']}/status", json={"status": "rejected"}, headers=hs)
    notes = (await client.get("/api/v1/notifications", headers=hd)).json()["data"]
    assert notes[0]["title"] == "Запрос отклонён"
    detail = (await client.get(f"{G}/{group['id']}", headers=hd)).json()["data"]
    assert detail["group"]["deleteRequested"] is False

    # с учениками запрос не отправить
    body = {"name": "Новый Ученик", "phone": "+992 90 555 55 55", "role": "student", "password": "secret123",
            "groupId": group["id"]}
    assert (await client.post("/api/v1/director/users", json=body, headers=hd)).status_code == 201
    res = await client.post(url, json={}, headers=hd)
    assert res.status_code == 409
    assert "ученики" in res.json()["error"]["message"]


async def test_mentor_edits_lessons_of_own_course_only(client):
    c, branch, hd, mentor, hm = await world(client)
    lesson_url = f"/api/v1/mentor/lessons/{c['l1']['id']}"

    # пока группы нет — курс не его
    assert (await client.get(lesson_url, headers=hm)).status_code == 403

    await new_group(client, hd, mentor)
    lesson = (await client.get(lesson_url, headers=hm)).json()["data"]
    # без доступа «Может создавать уроки» — только смотреть
    res = await client.put(lesson_url, json={**lesson, "theoryContent": "## Материал ментора"}, headers=hm)
    assert res.status_code == 403
    await client.patch(f"/api/v1/director/users/{mentor.id}/lesson-access", json={"enabled": True}, headers=hd)
    res = await client.put(lesson_url, json={**lesson, "theoryContent": "## Материал ментора"}, headers=hm)
    assert res.status_code == 200, res.text
    assert res.json()["data"]["theoryContent"] == "## Материал ментора"

    # в списке уроков ментора есть название курса
    lessons = (await client.get("/api/v1/mentor/course-lessons", headers=hm)).json()["data"]
    assert lessons[0]["trackTitle"] == "Fullstack + AI"

    # ученик не может
    assert (await client.get(lesson_url, headers=c["hst"])).status_code == 403
