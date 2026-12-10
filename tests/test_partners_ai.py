"""Этап 9.2: партнёры (курсы, конструктор, публичная страница, заявки) и AI-ментор."""

from tests.conftest import bearer, login, make_user
from tests.test_assessment import setup as group_setup

S = "/api/v1/superadmin/partners"
P = "/api/v1/partner"
PUB = "/api/v1/public/partners"


async def test_partner_full_flow(client):
    await make_user("superadmin@donish.tj", "super_admin")
    hs = bearer((await login(client, "superadmin")).json()["data"]["accessToken"])
    body = {"name": "Фарид Дизайнер", "phone": "+992 90 111 11 11", "login": "farid", "password": "secret123",
            "specialty": "UI/UX", "code": "Farid-Design", "sharePercent": 40}
    res = await client.post(S, json=body, headers=hs)
    assert res.status_code == 201, res.text
    partner = res.json()["data"]
    assert partner["code"] == "farid-design"
    assert (await client.post(S, json={**body, "login": "farid2"}, headers=hs)).status_code == 409  # ссылка занята

    hp = bearer((await login(client, "farid", "secret123")).json()["data"]["accessToken"])
    course = {"title": "UI/UX в Figma", "description": "Дизайн интерфейсов с нуля", "level": "beginner",
              "format": "online", "priceMonthly": 500, "durationMonths": 2, "lessonsCount": 16}
    res = await client.post(f"{P}/courses", json=course, headers=hp)
    assert res.status_code == 201, res.text
    cid = res.json()["data"]["id"]
    assert (await client.post(f"{P}/courses", json={**course, "priceMonthly": 10}, headers=hp)).status_code == 422

    # конструктор: модуль → урок → сохранить урок
    mod = (await client.post(f"{P}/courses/{cid}/modules", json={"title": "Основы"}, headers=hp)).json()["data"]
    lesson = (await client.post(f"{P}/modules/{mod['id']}/lessons", json={"title": "Что такое UX"}, headers=hp)).json()["data"]
    res = await client.put(f"{P}/lessons/{lesson['id']}", json={**lesson, "theoryContent": "## UX — это опыт"}, headers=hp)
    assert res.status_code == 200, res.text
    builder = (await client.get(f"{P}/courses/{cid}/modules", headers=hp)).json()["data"]
    assert builder["course"]["lessonsCount"] == 1 and builder["modules"][0]["lessons"][0]["title"] == "Что такое UX"

    # черновик на публичной странице не виден → публикуем
    assert (await client.get(f"{PUB}/farid-design")).json()["data"]["courses"] == []
    await client.patch(f"{P}/courses/{cid}", json={"status": "published"}, headers=hp)
    page = (await client.get(f"{PUB}/farid-design")).json()["data"]
    assert page["courses"][0]["program"] == [{"title": "Основы", "lessons": ["Что такое UX"]}]

    apply = {"name": "Ученик", "phone": "+992 93 222 22 22", "courseId": cid}
    assert (await client.post(f"{PUB}/farid-design/apply", json=apply)).status_code == 201
    assert (await client.post(f"{PUB}/farid-design/apply", json=apply)).status_code == 409  # уже оставил заявку

    [app] = (await client.get(f"{P}/students", headers=hp)).json()["data"]
    await client.patch(f"{P}/students/{app['id']}", json={"status": "enrolled"}, headers=hp)
    dash = (await client.get(f"{P}/dashboard", headers=hp)).json()["data"]
    assert dash["enrolled"] == 1 and dash["clicks"] == 2 and dash["monthlyIncome"] == 200  # 500 × 40%

    # курс с учениками не удалить
    assert (await client.delete(f"{P}/courses/{cid}", headers=hp)).status_code == 409

    # SuperAdmin выключает партнёра — страница пропадает, войти нельзя
    await client.patch(f"{S}/{partner['id']}", json={"isActive": False}, headers=hs)
    assert (await client.get(f"{PUB}/farid-design")).status_code == 404
    assert (await login(client, "farid", "secret123")).status_code != 200


async def test_ai_mentor(client):
    c, branch, hd, mentor, hm, group = await group_setup(client)
    ask = {"question": "Почему flex не ставит карточки в ряд?", "lessonId": c["l1"]["id"]}
    # по умолчанию AI в группе выключен — ментор включает
    assert (await client.post("/api/v1/ai/ask", json=ask, headers=c["hst"])).status_code == 403
    await client.patch(f"/api/v1/mentor/groups/{group['id']}/ai", json={"aiMentor": True}, headers=hm)
    res = await client.post("/api/v1/ai/ask", json=ask, headers=c["hst"])
    assert res.status_code == 200, res.text
    data = res.json()["data"]
    assert data["left"] == 19 and "ментор" in data["answer"]["text"]  # AI пока не подключён — заглушка

    info = (await client.get(f"/api/v1/mentor/groups/{group['id']}/ai", headers=hm)).json()["data"]
    assert info["weekCount"] == 1 and info["recent"][0]["lessonTitle"] == c["l1"]["title"]

    # ментор выключил AI для группы
    await client.patch(f"/api/v1/mentor/groups/{group['id']}/ai", json={"aiMentor": False, "aiHintsOnly": True}, headers=hm)
    assert (await client.post("/api/v1/ai/ask", json=ask, headers=c["hst"])).status_code == 403
