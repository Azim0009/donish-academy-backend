"""Задача 4.3 — прогресс: модули по порядку, тест перед завершением, Doll один раз."""

import asyncio

from tests.conftest import bearer, login, make_branch, make_user
from tests.test_learning import build_course, headers
from tests.test_quiz import question

D = "/api/v1/director"


async def setup(client, *, with_quiz=True):
    """Курс: модуль 1 (HTML с тестом, CSS), модуль 2 (React). Ученик вошёл."""
    branch = await make_branch()
    hd = await headers(client, "director@donish.tj", "director", branch)
    c = await build_course(client, hd)
    if with_quiz:
        lesson = (await client.get(f"{D}/lessons/{c['l1']['id']}", headers=hd)).json()["data"]
        saved = await client.put(f"{D}/lessons/{lesson['id']}", json={**lesson, "quiz": [question()]}, headers=hd)
        c["q1"] = saved.json()["data"]["quiz"][0]["id"]
    await make_user("superadmin@donish.tj", "super_admin")
    hs = bearer((await login(client, "superadmin")).json()["data"]["accessToken"])
    await client.patch(f"/api/v1/superadmin/tracks/{c['track']['id']}", json={"isActive": True}, headers=hs)
    c["student"] = await make_user(None, "student", phone="+992900000001", branch=branch)
    c["hst"] = bearer((await login(client, "900000001")).json()["data"]["accessToken"])
    return c


def complete(client, c, lesson):
    return client.post(f"/api/v1/progress/lesson/{c[lesson]['id']}/complete", headers=c["hst"])


async def test_modules_open_in_order(client):
    c = await setup(client)
    url = f"/api/v1/tracks/{c['track']['id']}/modules"
    mods = (await client.get(url, headers=c["hst"])).json()["data"]
    assert [m["status"] for m in mods] == ["in_progress", "locked"]
    assert [x["status"] for x in mods[0]["lessons"]] == ["in_progress", "not_started"]

    # урок закрытого модуля открыть нельзя
    res = await client.get(f"/api/v1/lessons/{c['l3']['id']}", headers=c["hst"])
    assert res.status_code == 403


async def test_quiz_required_then_doll_once(client):
    c = await setup(client)
    # без теста завершить нельзя
    res = await complete(client, c, "l1")
    assert res.status_code == 422
    assert res.json()["error"]["message"] == "Сначала сдайте тест урока"

    quiz_url = f"/api/v1/lessons/{c['l1']['id']}/quiz"
    await client.post(quiz_url, json={"answers": {c["q1"]: 1}}, headers=c["hst"])  # ошибка
    assert (await complete(client, c, "l1")).status_code == 422
    await client.post(quiz_url, json={"answers": {c["q1"]: 0}}, headers=c["hst"])  # верно

    res = await complete(client, c, "l1")
    assert res.json()["data"] == {"xpEarned": 50}
    # второй раз Doll не начисляются
    res = await complete(client, c, "l1")
    assert res.json()["data"] == {"xpEarned": 0}

    me = (await client.get("/api/v1/users/me", headers=c["hst"])).json()["data"]
    assert me["xp"] == 50


async def test_double_click_gives_doll_once(client):
    c = await setup(client, with_quiz=False)
    results = await asyncio.gather(complete(client, c, "l1"), complete(client, c, "l1"))
    earned = sorted(r.json()["data"]["xpEarned"] for r in results)
    assert earned == [0, 50]


async def test_next_module_opens_and_progress(client):
    c = await setup(client, with_quiz=False)
    await complete(client, c, "l1")
    await complete(client, c, "l2")

    mods = (await client.get(f"/api/v1/tracks/{c['track']['id']}/modules", headers=c["hst"])).json()["data"]
    assert [m["status"] for m in mods] == ["completed", "in_progress"]
    assert (await client.get(f"/api/v1/lessons/{c['l3']['id']}", headers=c["hst"])).status_code == 200

    track = (await client.get(f"/api/v1/tracks/{c['track']['id']}", headers=c["hst"])).json()["data"]
    assert track["progress"] == {"completedModules": 1, "totalModules": 2, "percent": 67}

    p = (await client.get("/api/v1/progress/me", headers=c["hst"])).json()["data"]
    assert p["xpEarned"] == 100
    assert p["level"] == 1
    assert p["xpForNextLevel"] == 300
    assert p["completedLessons"] == 2
    assert p["totalLessons"] == 3
    assert p["streakDays"] == 1
    assert p["currentLesson"]["title"] == "React"
    assert len(p["activityCalendar"]) == 112
    assert p["activityCalendar"][-1]["count"] == 2


async def test_staff_cannot_complete(client):
    """Ментор того же филиала видит урок, но завершать уроки может только ученик."""
    from sqlalchemy import select

    from app.core.database import SessionLocal
    from app.modules.branches.models import Branch

    c = await setup(client, with_quiz=False)
    async with SessionLocal() as db:
        branch = (await db.execute(select(Branch).where(Branch.name == "Душанбе"))).scalar_one()
    hm = await headers(client, "mentor@donish.tj", "mentor", branch)
    res = await client.post(f"/api/v1/progress/lesson/{c['l1']['id']}/complete", headers=hm)
    assert res.status_code == 403

    # ментор другого филиала курс вообще не видит
    other = await make_branch("Худжанд")
    h2 = await headers(client, "mentor2@donish.tj", "mentor", other)
    res = await client.post(f"/api/v1/progress/lesson/{c['l1']['id']}/complete", headers=h2)
    assert res.status_code == 404
