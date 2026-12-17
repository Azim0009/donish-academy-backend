"""Этап C: ментор добавляет модули и уроки, правит уроки — всё в черновик до одобрения директора."""

from tests.test_group_edit import new_group
from tests.test_groups import world

M = "/api/v1/mentor"


async def setup(client, *, access=True):
    c, branch, hd, mentor, hm = await world(client)
    await new_group(client, hd, mentor)
    if access:
        res = await client.patch(f"/api/v1/director/users/{mentor.id}/lesson-access", json={"enabled": True}, headers=hd)
        assert res.status_code == 200, res.text
    return c, hd, hm


async def test_without_access_mentor_cannot_add(client):
    c, hd, hm = await setup(client, access=False)
    res = await client.post(f"{M}/modules/{c['m1']['id']}/lessons", json={"title": "Flexbox"}, headers=hm)
    assert res.status_code == 403
    res = await client.post(f"{M}/tracks/{c['track']['id']}/modules", json={"title": "Месяц 3"}, headers=hm)
    assert res.status_code == 403
    # но в конструкторе курс виден, кнопок создания нет
    [track] = (await client.get(f"{M}/course-builder", headers=hm)).json()["data"]
    assert track["canCreate"] is False


async def test_new_module_and_lesson_hidden_from_student(client):
    c, hd, hm = await setup(client)
    res = await client.post(f"{M}/tracks/{c['track']['id']}/modules", json={"title": "Месяц 3"}, headers=hm)
    assert res.status_code == 201, res.text
    [track] = (await client.get(f"{M}/course-builder", headers=hm)).json()["data"]
    new_module = track["modules"][-1]
    assert new_module["kind"] == "draft" and new_module["status"] == "draft"

    # урок в новый модуль и урок в старый модуль
    res = await client.post(f"{M}/modules/{new_module['id']}/lessons", json={"title": "Node.js"}, headers=hm)
    assert res.status_code == 201, res.text
    draft = res.json()["data"]
    assert draft["isDraft"] is True
    res = await client.post(f"{M}/modules/{c['m1']['id']}/lessons", json={"title": "Flexbox"}, headers=hm)
    assert res.status_code == 201, res.text

    # ментор наполняет черновик
    saved = await client.put(f"{M}/draft-lessons/{draft['id']}", json={**draft, "theoryContent": "## Node"}, headers=hm)
    assert saved.status_code == 200, saved.text
    assert saved.json()["data"]["theoryContent"] == "## Node"

    # ученик ничего нового не видит: те же 2 модуля и 3 урока
    mods = (await client.get(f"/api/v1/tracks/{c['track']['id']}/modules", headers=c["hst"])).json()["data"]
    assert len(mods) == 2 and sum(len(m["lessons"]) for m in mods) == 3
    assert (await client.get(f"/api/v1/lessons/{draft['id']}", headers=c["hst"])).status_code == 404


async def test_edit_of_approved_lesson_waits_for_review(client):
    c, hd, hm = await setup(client)  # править можно только с доступом от директора (этап 5)
    url = f"{M}/lessons/{c['l1']['id']}"
    lesson = (await client.get(url, headers=hm)).json()["data"]
    res = await client.put(url, json={**lesson, "theoryContent": "## Новая теория"}, headers=hm)
    assert res.status_code == 200, res.text
    assert res.json()["data"]["reviewStatus"] == "draft"
    # ментор видит свою правку, ученик — старую версию
    assert (await client.get(url, headers=hm)).json()["data"]["theoryContent"] == "## Новая теория"
    student = (await client.get(f"/api/v1/lessons/{c['l1']['id']}", headers=c["hst"])).json()["data"]
    assert student["theoryContent"] != "## Новая теория"


async def test_submit_notifies_director(client):
    c, hd, hm = await setup(client)
    await client.post(f"{M}/modules/{c['m1']['id']}/lessons", json={"title": "Flexbox"}, headers=hm)
    res = await client.post(f"{M}/tracks/{c['track']['id']}/submit", headers=hm)
    assert res.status_code == 200, res.text
    assert res.json()["data"]["sent"] == 1
    [track] = (await client.get(f"{M}/course-builder", headers=hm)).json()["data"]
    assert track["pending"] == 1 and track["toSend"] == 0
    notes = (await client.get("/api/v1/notifications", headers=hd)).json()["data"]
    assert notes[0]["title"] == "Уроки на проверку"
    # второй раз отправлять нечего
    assert (await client.post(f"{M}/tracks/{c['track']['id']}/submit", headers=hm)).status_code == 422


async def test_delete_draft(client):
    c, hd, hm = await setup(client)
    draft = (await client.post(f"{M}/modules/{c['m1']['id']}/lessons", json={"title": "Flexbox"}, headers=hm)).json()["data"]
    assert (await client.delete(f"{M}/draft-lessons/{draft['id']}", headers=hm)).status_code == 200
    [track] = (await client.get(f"{M}/course-builder", headers=hm)).json()["data"]
    assert all(lesson["kind"] == "lesson" for m in track["modules"] for lesson in m["lessons"])
