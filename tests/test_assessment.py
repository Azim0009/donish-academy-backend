"""Этап 5: работы учеников (отправка → проверка ментором) и журнал баллов."""

import uuid

from tests.conftest import bearer, login, make_user
from tests.test_groups import G, staff, world

M = "/api/v1/mentor"


async def put_in_group(student_id, group_id):
    from app.core.database import SessionLocal
    from app.modules.users.models import User

    async with SessionLocal() as db:
        user = await db.get(User, uuid.UUID(str(student_id)))
        user.group_id = uuid.UUID(group_id)
        await db.commit()


async def setup(client):
    """Группа с ментором и ученик 900000001 в ней."""
    c, branch, hd, mentor, hm = await world(client)
    group = (await client.post(G, json={"name": "FS-01", "mentorId": str(mentor.id)}, headers=hd)).json()["data"]
    await put_in_group(c["student"].id, group["id"])
    return c, branch, hd, mentor, hm, group


CODE = {"html": "<h1>Привет</h1>", "css": "h1{color:red}", "js": ""}


async def test_submit_review_flow(client):
    c, branch, hd, mentor, hm, group = await setup(client)
    url = f"/api/v1/exercises/{c['l1']['id']}/submit"

    res = await client.post(url, json={"code": CODE}, headers=c["hst"])
    assert res.status_code == 201, res.text
    assert res.json()["data"]["status"] == "pending"
    # пока на проверке — второй раз нельзя
    assert (await client.post(url, json={"code": CODE}, headers=c["hst"])).status_code == 409

    # работа в очереди ментора и на его главной
    queue = (await client.get(f"{M}/submissions", params={"status": "pending"}, headers=hm)).json()["data"]
    assert len(queue) == 1
    sub = queue[0]
    assert sub["groupName"] == "FS-01"
    assert sub["code"]["html"] == "<h1>Привет</h1>"
    assert sub["attempt"] == 1
    dash = (await client.get(f"{M}/dashboard", headers=hm)).json()["data"]
    assert dash["pendingCount"] == 1
    # ментор получил уведомление со ссылкой прямо на работу
    notes = (await client.get("/api/v1/notifications", headers=hm)).json()["data"]
    assert notes[0]["title"] == "Новая работа на проверку"
    assert notes[0]["link"] == f"/mentor/submissions/{sub['id']}"
    assert dash["groups"][0]["pendingReviews"] == 1

    # «не принято» без комментария нельзя
    review = f"{M}/submissions/{sub['id']}/review"
    assert (await client.post(review, json={"status": "failed", "feedback": ""}, headers=hm)).status_code == 400
    res = await client.post(review, json={"status": "failed", "feedback": "Добавь заголовок h2"}, headers=hm)
    assert res.json()["data"]["status"] == "failed"
    assert (await client.post(review, json={"status": "passed"}, headers=hm)).status_code == 409

    # вторая попытка → принято → больше отправлять не нужно
    res = await client.post(url, json={"code": CODE}, headers=c["hst"])
    second = res.json()["data"]["id"]
    one = (await client.get(f"{M}/submissions/{second}", headers=hm)).json()["data"]
    assert one["attempt"] == 2
    await client.post(f"{M}/submissions/{second}/review", json={"status": "passed"}, headers=hm)
    assert (await client.post(url, json={"code": CODE}, headers=c["hst"])).status_code == 409

    # работы видны в карточке ученика
    detail = (await client.get(f"{M}/students/{c['student'].id}", headers=hm)).json()["data"]
    assert [s["status"] for s in detail["submissions"]] == ["passed", "failed"]


async def test_other_mentor_and_no_group(client):
    c, branch, hd, mentor, hm, group = await setup(client)
    await client.post(f"/api/v1/exercises/{c['l1']['id']}/submit", json={"code": CODE}, headers=c["hst"])
    other, h2 = await staff(client, "mentor2@donish.tj", "mentor", branch)
    assert (await client.get(f"{M}/submissions", headers=h2)).json()["data"] == []
    sub = (await client.get(f"{M}/submissions", headers=hm)).json()["data"][0]
    assert (await client.get(f"{M}/submissions/{sub['id']}", headers=h2)).status_code == 404

    # ученик без группы — работу некому проверить
    await make_user(None, "student", phone="+992900000009", branch=branch)
    hs = bearer((await login(client, "900000009")).json()["data"]["accessToken"])
    res = await client.post(f"/api/v1/exercises/{c['l1']['id']}/submit", json={"code": CODE}, headers=hs)
    assert res.status_code == 409


async def week(client, hm, student_id, w, exam, **kw):
    body = {"studentId": str(student_id), "month": 1, "week": w,
            "a1": 2, "a2": 2, "a3": 2, "h1": 10, "h2": 10, "h3": 10, "bonus": 0, "exam": exam, **kw}
    return await client.put(f"{M}/scores", json=body, headers=hm)


async def test_scores_journal_and_extra_exam(client):
    c, branch, hd, mentor, hm, group = await setup(client)
    sid = c["student"].id

    # значения больше максимума обрезаются: посещение до 2, экзамен до 50
    res = await week(client, hm, sid, 1, 99, a1=5)
    assert res.status_code == 200, res.text
    assert res.json()["data"]["a1"] == 2 and res.json()["data"]["exam"] == 50

    journal = (await client.get(f"{M}/groups/{group['id']}/scores", headers=hm)).json()["data"]
    assert journal["month"] == 1 and journal["currentMonth"] == 1
    assert [s["name"] for s in journal["students"]] == [c["student"].name]
    assert len(journal["weeks"]) == 1
    # месяц, который ещё не начался
    assert (await client.get(f"{M}/groups/{group['id']}/scores", params={"month": 2}, headers=hm)).status_code == 400

    # доп. экзамен нельзя, пока месяц не закончен
    extra = {"studentId": str(sid), "month": 1, "passed": True}
    assert (await client.put(f"{M}/extra-exam", json=extra, headers=hm)).status_code == 400

    # 4 недели по 77 баллов (36 + 41) → итог 77 → доп. экзамен
    for w in range(1, 5):
        await week(client, hm, sid, w, 41)
    res = await client.put(f"{M}/extra-exam", json=extra, headers=hm)
    assert res.status_code == 200, res.text

    # ученик видит свои баллы
    mine = (await client.get("/api/v1/progress/scores", headers=c["hst"])).json()["data"]
    assert mine["groupName"] == "FS-01"
    month = mine["months"][0]
    assert [w["exam"] for w in month["weeks"]] == [41, 41, 41, 41]
    assert month["extra"]["passed"] is True

    # чужой ментор баллы не ставит
    other, h2 = await staff(client, "mentor2@donish.tj", "mentor", branch)
    assert (await week(client, h2, sid, 1, 10)).status_code == 403


async def test_lesson_shows_my_submission(client):
    """Ученик видит в уроке статус своей домашки и комментарий ментора."""
    c, branch, hd, mentor, hm, group = await setup(client)
    lesson_url = f"/api/v1/lessons/{c['l1']['id']}"
    assert (await client.get(lesson_url, headers=c["hst"])).json()["data"]["mySubmission"] is None

    await client.post(f"/api/v1/exercises/{c['l1']['id']}/submit", json={"code": CODE}, headers=c["hst"])
    mine = (await client.get(lesson_url, headers=c["hst"])).json()["data"]["mySubmission"]
    assert mine["status"] == "pending"
    assert mine["code"]["html"] == "<h1>Привет</h1>"

    sub = (await client.get(f"{M}/submissions", headers=hm)).json()["data"][0]
    await client.post(f"{M}/submissions/{sub['id']}/review", json={"status": "failed", "feedback": "Добавь h2"}, headers=hm)
    mine = (await client.get(lesson_url, headers=c["hst"])).json()["data"]["mySubmission"]
    assert mine["status"] == "failed"
    assert mine["feedback"] == "Добавь h2"
