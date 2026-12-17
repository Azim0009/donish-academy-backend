"""Этап E: курс партнёра публикуется только после проверки.
Онлайн-партнёр → SuperAdmin, офлайн → директор его филиала."""

from tests.conftest import bearer, login, make_branch, make_user

S = "/api/v1/superadmin/partners"
P = "/api/v1/partner"
R = "/api/v1/partner-review"
COURSE = {"title": "UI/UX в Figma", "description": "Дизайн интерфейсов с нуля", "level": "beginner",
          "format": "online", "priceMonthly": 500, "durationMonths": 2, "lessonsCount": 16}


async def setup(client, offline: bool = False):
    await make_user("superadmin@donish.tj", "super_admin")
    hs = bearer((await login(client, "superadmin")).json()["data"]["accessToken"])
    branch = await make_branch()
    await make_user("director@donish.tj", "director", branch=branch)
    hd = bearer((await login(client, "director")).json()["data"]["accessToken"])
    body = {"name": "Фарид", "phone": "+992 90 111 11 11", "login": "farid", "password": "secret123",
            "specialty": "UI/UX", "sharePercent": 40}
    if offline:
        body |= {"mode": "offline", "branchId": str(branch.id)}
    assert (await client.post(S, json=body, headers=hs)).status_code == 201
    hp = bearer((await login(client, "farid", "secret123")).json()["data"]["accessToken"])
    cid = (await client.post(f"{P}/courses", json=COURSE, headers=hp)).json()["data"]["id"]
    return hs, hd, hp, cid, branch


async def add_lesson(client, hp, cid):
    mod = (await client.post(f"{P}/courses/{cid}/modules", json={"title": "Месяц 1"}, headers=hp)).json()["data"]
    return (await client.post(f"{P}/modules/{mod['id']}/lessons", json={"title": "Что такое UX"}, headers=hp)).json()["data"]


async def test_online_partner_checked_by_superadmin(client):
    hs, hd, hp, cid, _ = await setup(client)
    # пустой курс не отправить
    assert (await client.post(f"{P}/courses/{cid}/submit", headers=hp)).status_code == 422
    lesson = await add_lesson(client, hp, cid)
    assert (await client.post(f"{P}/courses/{cid}/submit", headers=hp)).json()["data"]["status"] == "pending"

    # директор онлайн-курс не видит, SuperAdmin видит
    assert (await client.get(R, headers=hd)).json()["data"] == []
    assert (await client.post(f"{R}/courses/{cid}/approve", headers=hd)).status_code == 404
    [item] = (await client.get(R, headers=hs)).json()["data"]
    assert item["partnerName"] == "Фарид" and item["modules"][0]["lessons"][0]["title"] == "Что такое UX"
    view = (await client.get(f"{R}/lessons/{lesson['id']}", headers=hs)).json()["data"]
    assert view["title"] == "Что такое UX"

    # вернуть с комментарием
    res = await client.post(f"{R}/courses/{cid}/return", json={"comment": "Добавьте видео"}, headers=hs)
    assert res.status_code == 200, res.text
    course = (await client.get(f"{P}/courses", headers=hp)).json()["data"][0]
    assert course["status"] == "returned" and course["reviewComment"] == "Добавьте видео"
    notes = (await client.get("/api/v1/notifications", headers=hp)).json()["data"]
    assert notes[0]["title"] == "Вернули на доработку: UI/UX в Figma"

    # снова отправил → принято → опубликован
    await client.post(f"{P}/courses/{cid}/submit", headers=hp)
    res = await client.post(f"{R}/courses/{cid}/approve", headers=hs)
    assert res.json()["data"]["status"] == "published", res.text
    assert (await client.get(R, headers=hs)).json()["data"] == []

    # правка опубликованного курса → снова на проверку
    await client.put(f"{P}/lessons/{lesson['id']}", json={**lesson, "theoryContent": "## Новое"}, headers=hp)
    course = (await client.get(f"{P}/courses", headers=hp)).json()["data"][0]
    assert course["status"] == "pending"
    # снять с публикации партнёр может сам
    res = await client.patch(f"{P}/courses/{cid}", json={"status": "draft"}, headers=hp)
    assert res.json()["data"]["status"] == "draft"


async def test_offline_partner_checked_by_branch_director(client):
    hs, hd, hp, cid, _ = await setup(client, offline=True)
    await add_lesson(client, hp, cid)
    await client.post(f"{P}/courses/{cid}/submit", headers=hp)

    # SuperAdmin офлайн-курс не проверяет, директор филиала — да
    assert (await client.get(R, headers=hs)).json()["data"] == []
    [item] = (await client.get(R, headers=hd)).json()["data"]
    assert item["course"]["id"] == cid
    notes = (await client.get("/api/v1/notifications", headers=hd)).json()["data"]
    assert notes[0]["title"] == "Курс партнёра на проверку"

    # директор другого филиала не видит
    other = await make_branch("Худжанд")
    await make_user("director2@donish.tj", "director", branch=other)
    h2 = bearer((await login(client, "director2")).json()["data"]["accessToken"])
    assert (await client.get(R, headers=h2)).json()["data"] == []
    assert (await client.post(f"{R}/courses/{cid}/approve", headers=h2)).status_code == 404

    res = await client.post(f"{R}/courses/{cid}/approve", headers=hd)
    assert res.json()["data"]["status"] == "published", res.text
    notes = (await client.get("/api/v1/notifications", headers=hp)).json()["data"]
    assert notes[0]["title"] == "Принято: UI/UX в Figma"


async def test_edit_while_pending_returns_to_draft(client):
    """Партнёр поменял курс, пока он на проверке, — курс снимается с проверки."""
    hs, hd, hp, cid, _ = await setup(client)
    lesson = await add_lesson(client, hp, cid)
    await client.post(f"{P}/courses/{cid}/submit", headers=hp)
    await client.put(f"{P}/lessons/{lesson['id']}", json={**lesson, "theoryContent": "## Реклама"}, headers=hp)
    assert (await client.get(f"{P}/courses", headers=hp)).json()["data"][0]["status"] == "draft"
    assert (await client.get(R, headers=hs)).json()["data"] == []
    assert (await client.post(f"{R}/courses/{cid}/approve", headers=hs)).status_code == 409
