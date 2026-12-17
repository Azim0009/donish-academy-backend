"""Этап 9.2: партнёры (курсы, конструктор, свои ученики) и AI-ментор."""

from tests.conftest import bearer, login, make_branch, make_user
from tests.test_assessment import setup as group_setup

S = "/api/v1/superadmin/partners"
P = "/api/v1/partner"


async def test_partner_full_flow(client):
    await make_user("superadmin@donish.tj", "super_admin")
    hs = bearer((await login(client, "superadmin")).json()["data"]["accessToken"])
    body = {"name": "Фарид Дизайнер", "phone": "+992 90 111 11 11", "login": "farid", "password": "secret123",
            "specialty": "UI/UX", "sharePercent": 40}
    res = await client.post(S, json=body, headers=hs)
    assert res.status_code == 201, res.text
    partner = res.json()["data"]
    assert partner["code"] == "farid"  # код создаётся сам из логина
    assert (await client.post(S, json=body, headers=hs)).status_code == 409  # логин занят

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

    # сам опубликовать нельзя — только через проверку SuperAdmin (онлайн-партнёр)
    assert (await client.patch(f"{P}/courses/{cid}", json={"status": "published"}, headers=hp)).status_code == 422
    assert (await client.post(f"{P}/courses/{cid}/submit", headers=hp)).json()["data"]["status"] == "pending"
    res = await client.post(f"/api/v1/partner-review/courses/{cid}/approve", headers=hs)
    assert res.json()["data"]["status"] == "published", res.text

    # партнёр сам добавляет своего ученика (публичной ссылки /p/ больше нет)
    student = {"name": "Ученик", "phone": "+992 93 222 22 22", "courseId": cid}
    res = await client.post(f"{P}/students", json=student, headers=hp)
    assert res.status_code == 201, res.text
    assert res.json()["data"]["status"] == "enrolled"
    assert (await client.post(f"{P}/students", json=student, headers=hp)).status_code == 409  # уже записан
    assert (await client.get("/api/v1/public/partners/farid")).status_code == 404

    dash = (await client.get(f"{P}/dashboard", headers=hp)).json()["data"]
    assert dash["enrolled"] == 1 and dash["monthlyIncome"] == 200  # 500 × 40%

    # курс с учениками не удалить
    assert (await client.delete(f"{P}/courses/{cid}", headers=hp)).status_code == 409

    # SuperAdmin выключает партнёра — войти нельзя
    await client.patch(f"{S}/{partner['id']}", json={"isActive": False}, headers=hs)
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


async def test_partner_online_or_offline_branch(client):
    """Онлайн-партнёр — без филиала; офлайн — обязательно активный филиал. Формат можно поменять."""
    await make_user("superadmin@donish.tj", "super_admin")
    hs = bearer((await login(client, "superadmin")).json()["data"]["accessToken"])
    branch = await make_branch()
    base = {"name": "Фарид Дизайнер", "phone": "+992 90 111 11 11", "password": "secret123",
            "specialty": "UI/UX", "sharePercent": 40}

    online = (await client.post(S, json={**base, "login": "online.p"}, headers=hs)).json()["data"]
    assert online["mode"] == "online" and online["branchId"] is None

    bad = await client.post(S, json={**base, "login": "offline.bad", "mode": "offline"}, headers=hs)
    assert bad.status_code == 422 and "branchId" in bad.json()["error"]["fields"]

    res = await client.post(S, json={**base, "login": "offline.p", "mode": "offline", "branchId": str(branch.id)}, headers=hs)
    assert res.status_code == 201, res.text
    offline = res.json()["data"]
    assert offline["mode"] == "offline" and offline["branchName"] == "Душанбе"

    # онлайн → офлайн и обратно
    moved = (await client.patch(f"{S}/{online['id']}", json={"mode": "offline", "branchId": str(branch.id)}, headers=hs)).json()["data"]
    assert moved["mode"] == "offline" and moved["branchId"] == str(branch.id)
    back = (await client.patch(f"{S}/{online['id']}", json={"mode": "online"}, headers=hs)).json()["data"]
    assert back["mode"] == "online" and back["branchId"] is None
