"""Задача 4.1 — курсы, модули, уроки."""

from tests.conftest import bearer, login, make_branch, make_user

D = "/api/v1/director"


async def headers(client, email: str, role: str, branch=None) -> dict:
    await make_user(email, role, branch=branch)
    res = await login(client, email.split("@")[0])
    return bearer(res.json()["data"]["accessToken"])


async def build_course(client, hd) -> dict:
    """Директор создаёт курс с двумя модулями и тремя уроками."""
    track = (await client.post(f"{D}/tracks", json={"title": "Fullstack + AI"}, headers=hd)).json()["data"]
    m1 = (await client.post(f"{D}/tracks/{track['id']}/modules", json={"title": "Месяц 1"}, headers=hd)).json()["data"]
    m2 = (await client.post(f"{D}/tracks/{track['id']}/modules", json={"title": "Месяц 2"}, headers=hd)).json()["data"]
    l1 = (await client.post(f"{D}/modules/{m1['id']}/lessons", json={"title": "HTML"}, headers=hd)).json()["data"]
    l2 = (await client.post(f"{D}/modules/{m1['id']}/lessons", json={"title": "CSS"}, headers=hd)).json()["data"]
    l3 = (await client.post(f"{D}/modules/{m2['id']}/lessons", json={"title": "React"}, headers=hd)).json()["data"]
    return {"track": track, "m1": m1, "m2": m2, "l1": l1, "l2": l2, "l3": l3}


async def test_director_builds_course(client):
    branch = await make_branch()
    hd = await headers(client, "director@donish.tj", "director", branch)
    c = await build_course(client, hd)

    # новый курс выключен — пока его не включит SuperAdmin
    assert c["track"]["isActive"] is False
    assert [c["m1"]["order"], c["m2"]["order"]] == [1, 2]
    assert [c["l1"]["order"], c["l2"]["order"]] == [1, 2]

    res = await client.get(f"{D}/tracks/{c['track']['id']}/modules", headers=hd)
    data = res.json()["data"]
    assert data["track"]["modulesCount"] == 2
    assert data["track"]["lessonsCount"] == 3
    assert [x["title"] for x in data["modules"][0]["lessons"]] == ["HTML", "CSS"]


async def test_reorder_modules(client):
    branch = await make_branch()
    hd = await headers(client, "director@donish.tj", "director", branch)
    c = await build_course(client, hd)
    url = f"{D}/tracks/{c['track']['id']}/modules"

    res = await client.put(url, json={"order": [c["m2"]["id"], c["m1"]["id"]]}, headers=hd)
    assert res.status_code == 200
    titles = [m["title"] for m in (await client.get(url, headers=hd)).json()["data"]["modules"]]
    assert titles == ["Месяц 2", "Месяц 1"]

    # нельзя потерять модуль при перестановке
    res = await client.put(url, json={"order": [c["m1"]["id"]]}, headers=hd)
    assert res.status_code == 422


async def test_director_edits_lesson_and_student_sees_it(client):
    branch = await make_branch()
    hd = await headers(client, "director@donish.tj", "director", branch)
    c = await build_course(client, hd)
    lesson_url = f"{D}/lessons/{c['l1']['id']}"
    lesson = (await client.get(lesson_url, headers=hd)).json()["data"]

    lesson.update(
        title="HTML: каркас",
        theoryContent="## Теги",
        videoUrl="https://www.youtube.com/watch?v=UB1O30fR-EE",
        exampleCode={"html": "<h1>Hi</h1>", "css": "", "js": ""},
        exercise={
            "type": "code", "title": "Кнопка", "description": "Сделай кнопку", "criteria": ["Есть button"],
            "starterCode": {"html": "", "css": "", "js": ""},
            "solutionCode": {"html": "<button>Ok</button>", "css": "", "js": ""},
        },
        quiz=[{"type": "single_choice", "question": "Главный заголовок?", "options": ["<h1>", "<p>"],
               "correctAnswerIndex": 0}],
    )
    res = await client.put(lesson_url, json=lesson, headers=hd)
    assert res.status_code == 200, res.text
    saved = res.json()["data"]
    assert saved["title"] == "HTML: каркас"
    assert saved["quiz"][0]["id"]  # id вопроса появился
    assert saved["nextLessonId"] == c["l2"]["id"]

    # включаем курс → ученик видит изменения
    await make_user("superadmin@donish.tj", "super_admin")
    hs = bearer((await login(client, "superadmin")).json()["data"]["accessToken"])
    await client.patch(f"/api/v1/superadmin/tracks/{c['track']['id']}", json={"isActive": True}, headers=hs)

    await make_user(None, "student", phone="+992900000001", branch=branch)
    hst = bearer((await login(client, "900000001")).json()["data"]["accessToken"])
    seen = (await client.get(f"/api/v1/lessons/{c['l1']['id']}", headers=hst)).json()["data"]
    assert seen["title"] == "HTML: каркас"
    assert seen["videoUrl"].startswith("https://")
    assert seen["exercise"]["id"] == c["l1"]["id"]
    # готовое решение ученику не отдаём
    assert seen["exercise"]["solutionCode"] is None

    # последний урок 1-го модуля ведёт к первому уроку 2-го
    last = (await client.get(f"/api/v1/lessons/{c['l2']['id']}", headers=hst)).json()["data"]
    assert last["nextLessonId"] == c["l3"]["id"]
    # список уроков модуля для ученика
    mods = (await client.get(f"/api/v1/tracks/{c['track']['id']}/modules", headers=hst)).json()["data"]
    assert mods[0]["lessons"][0]["hasVideo"] is True
    assert mods[0]["lessons"][0]["hasExercise"] is True
    assert mods[0]["lessons"][0]["quizCount"] == 1


async def test_bad_video_url(client):
    branch = await make_branch()
    hd = await headers(client, "director@donish.tj", "director", branch)
    c = await build_course(client, hd)
    lesson = (await client.get(f"{D}/lessons/{c['l1']['id']}", headers=hd)).json()["data"]
    res = await client.put(f"{D}/lessons/{c['l1']['id']}", json={**lesson, "videoUrl": "javascript:alert(1)"}, headers=hd)
    assert res.status_code == 422
    assert "videoUrl" in res.json()["error"]["fields"]


async def test_student_does_not_see_inactive_course(client):
    branch = await make_branch()
    hd = await headers(client, "director@donish.tj", "director", branch)
    c = await build_course(client, hd)
    await make_user(None, "student", phone="+992900000001", branch=branch)
    hst = bearer((await login(client, "900000001")).json()["data"]["accessToken"])

    assert (await client.get("/api/v1/tracks", headers=hst)).json()["data"] == []
    assert (await client.get(f"/api/v1/lessons/{c['l1']['id']}", headers=hst)).status_code == 404


async def test_only_director_edits(client):
    branch = await make_branch()
    hd = await headers(client, "director@donish.tj", "director", branch)
    c = await build_course(client, hd)
    hm = await headers(client, "mentor@donish.tj", "mentor", branch)
    res = await client.post(f"{D}/modules/{c['m1']['id']}/lessons", json={"title": "Взлом"}, headers=hm)
    assert res.status_code == 403


async def test_super_admin_toggles_course_and_audit(client):
    await make_user("superadmin@donish.tj", "super_admin")
    hs = bearer((await login(client, "superadmin")).json()["data"]["accessToken"])
    branch = await make_branch()
    hd = await headers(client, "director@donish.tj", "director", branch)
    c = await build_course(client, hd)

    res = await client.get("/api/v1/superadmin/tracks", headers=hs)
    # курс принадлежит филиалу директора
    assert res.json()["data"][0]["branches"] == [{"id": str(branch.id), "name": "Душанбе", "students": 0}]
    res = await client.patch(f"/api/v1/superadmin/tracks/{c['track']['id']}", json={"isActive": True}, headers=hs)
    assert res.json()["data"]["isActive"] is True

    logs = (await client.get("/api/v1/superadmin/audit-logs", params={"action": "ChangeStatus"}, headers=hs)).json()
    assert logs["data"][0]["description"] == "Курс «Fullstack + AI» включён"


async def test_courses_of_other_branch_are_hidden(client):
    """Курсы филиала 1 не видят директор и ученик филиала 2."""
    b1 = await make_branch("Душанбе")
    b2 = await make_branch("Худжанд")
    hd1 = await headers(client, "director@donish.tj", "director", b1)
    c = await build_course(client, hd1)
    await make_user("superadmin@donish.tj", "super_admin")
    hs = bearer((await login(client, "superadmin")).json()["data"]["accessToken"])
    await client.patch(f"/api/v1/superadmin/tracks/{c['track']['id']}", json={"isActive": True}, headers=hs)

    hd2 = await headers(client, "director2@donish.tj", "director", b2)
    assert (await client.get(f"{D}/tracks", headers=hd2)).json()["data"] == []
    assert (await client.get(f"{D}/tracks/{c['track']['id']}/modules", headers=hd2)).status_code == 404
    assert (await client.get(f"{D}/lessons/{c['l1']['id']}", headers=hd2)).status_code == 404
    # и группу по чужому курсу не открыть
    res = await client.post("/api/v1/director/groups", json={"name": "X-01", "trackId": c["track"]["id"]}, headers=hd2)
    assert res.status_code == 422

    await make_user(None, "student", phone="+992900000002", branch=b2)
    hst = bearer((await login(client, "900000002")).json()["data"]["accessToken"])
    assert (await client.get("/api/v1/tracks", headers=hst)).json()["data"] == []
    assert (await client.get(f"/api/v1/lessons/{c['l1']['id']}", headers=hst)).status_code == 404


async def test_director_deletes_course_without_groups(client):
    branch = await make_branch()
    hd = await headers(client, "director@donish.tj", "director", branch)
    c = await build_course(client, hd)
    url = f"{D}/tracks/{c['track']['id']}"

    # курс с группой удалить нельзя
    await make_user("superadmin@donish.tj", "super_admin")
    hs = bearer((await login(client, "superadmin")).json()["data"]["accessToken"])
    await client.patch(f"/api/v1/superadmin/tracks/{c['track']['id']}", json={"isActive": True}, headers=hs)
    group = (await client.post("/api/v1/director/groups", json={"name": "G-1", "trackId": c["track"]["id"]}, headers=hd)).json()["data"]
    res = await client.delete(url, headers=hd)
    assert res.status_code == 409

    # директор другого филиала не видит курс
    other = await make_branch("Худжанд")
    h2 = await headers(client, "director2@donish.tj", "director", other)
    assert (await client.delete(url, headers=h2)).status_code == 404

    # без групп — удаляется вместе с модулями и уроками
    import uuid

    from app.core.database import SessionLocal
    from app.modules.groups.models import Group

    async with SessionLocal() as db:
        await db.delete(await db.get(Group, uuid.UUID(group["id"])))
        await db.commit()
    assert (await client.delete(url, headers=hd)).status_code == 200
    assert (await client.get(f"{D}/tracks", headers=hd)).json()["data"] == []
    assert (await client.get(f"{D}/lessons/{c['l1']['id']}", headers=hd)).status_code == 404


async def test_partner_never_sees_company_courses(client):
    """Партнёр видит только свои курсы. Курсы компании — нет, даже если он прикреплён к филиалу."""
    branch = await make_branch()
    hd = await headers(client, "director@donish.tj", "director", branch)
    c = await build_course(client, hd)
    await make_user("superadmin@donish.tj", "super_admin")
    hs = bearer((await login(client, "superadmin")).json()["data"]["accessToken"])
    await client.patch(f"/api/v1/superadmin/tracks/{c['track']['id']}", json={"isActive": True}, headers=hs)

    # ученик филиала курс видит (проверяем, что курс вообще доступен)
    await make_user(None, "student", phone="+992900000001", branch=branch)
    hst = bearer((await login(client, "900000001")).json()["data"]["accessToken"])
    assert len((await client.get("/api/v1/tracks", headers=hst)).json()["data"]) == 1

    # партнёр без филиала (онлайн) и партнёр в филиале (офлайн) — курсов компании не видят
    await make_user("online.partner@donish.tj", "partner")
    await make_user("offline.partner@donish.tj", "partner", branch=branch)
    for who in ("online.partner", "offline.partner"):
        hp = bearer((await login(client, who)).json()["data"]["accessToken"])
        assert (await client.get("/api/v1/tracks", headers=hp)).json()["data"] == []
        assert (await client.get(f"/api/v1/tracks/{c['track']['id']}", headers=hp)).status_code == 404
        assert (await client.get(f"/api/v1/lessons/{c['l1']['id']}", headers=hp)).status_code == 404
