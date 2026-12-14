"""Задача 4.5 — онлайн-уроки: ментор назначает урок со ссылкой, ученик видит его и запись."""

from datetime import UTC, datetime, timedelta

from tests.conftest import bearer, login
from tests.test_groups import G, world

L = "/api/v1/mentor/live-sessions"


async def prepare(client, fmt="online"):
    c, branch, hd, mentor, hm = await world(client)
    body = {"name": "FS-01", "mentorId": str(mentor.id), "format": fmt}
    if fmt == "offline":
        body["room"] = "Кабинет 1"
    group = (await client.post(G, json=body, headers=hd)).json()["data"]
    student = {"name": "Ученик Группы", "phone": "+992 90 777 77 77", "role": "student",
               "password": "secret123", "groupId": group["id"]}
    await client.post("/api/v1/director/users", json=student, headers=hd)
    hs = bearer((await login(client, "907777777", "secret123")).json()["data"]["accessToken"])
    return c, group, hm, hs


def session_body(c, group, **kw):
    starts = (datetime.now(UTC) + timedelta(days=1)).isoformat()
    return {"groupId": group["id"], "lessonId": c["l1"]["id"], "startsAt": starts, "durationMinutes": 120,
            "joinUrl": "https://meet.google.com/abc-defg-hij", "recordingUrl": None, **kw}


async def test_mentor_schedules_student_sees(client):
    c, group, hm, hs = await prepare(client)
    lessons = (await client.get("/api/v1/mentor/course-lessons", headers=hm)).json()["data"]
    assert [x["number"] for x in lessons] == [1, 2, 3]
    assert lessons[2]["moduleTitle"] == "Месяц 2"

    res = await client.post(L, json=session_body(c, group), headers=hm)
    assert res.status_code == 201, res.text
    session = res.json()["data"]
    assert session["provider"] == "google_meet"
    assert session["lessonOrder"] == 1
    assert session["groupName"] == "FS-01"

    mine = (await client.get("/api/v1/live-sessions/me", headers=hs)).json()["data"]
    assert [x["id"] for x in mine] == [session["id"]]
    # ученик получил уведомление об онлайн-уроке
    notes = (await client.get("/api/v1/notifications", headers=hs)).json()["data"]
    assert notes[0]["title"] == "Онлайн-урок" and notes[0]["link"] == "/student/live"

    # запись после урока видна прямо внутри урока
    rec = "https://www.youtube.com/watch?v=UB1O30fR-EE"
    res = await client.patch(f"{L}/{session['id']}", json={"recordingUrl": rec}, headers=hm)
    assert res.json()["data"]["recordingUrl"] == rec
    lesson = (await client.get(f"/api/v1/lessons/{c['l1']['id']}", headers=hs)).json()["data"]
    assert lesson["recordingUrl"] == rec
    assert lesson["liveSession"]["id"] == session["id"]


async def test_rules(client):
    c, group, hm, hs = await prepare(client)
    # только https
    res = await client.post(L, json=session_body(c, group, joinUrl="http://zoom.us/j/1"), headers=hm)
    assert res.status_code == 422
    # урок не из курса группы — нельзя
    res = await client.post(L, json=session_body(c, group, lessonId="00000000-0000-0000-0000-000000000000"), headers=hm)
    assert res.status_code == 422


async def test_offline_group_has_no_online_lessons(client):
    c, group, hm, hs = await prepare(client, fmt="offline")
    res = await client.post(L, json=session_body(c, group), headers=hm)
    assert res.status_code == 422
    assert res.json()["error"]["message"] == "Группа занимается офлайн — онлайн-урок не нужен"


async def test_cancel_and_delete(client):
    c, group, hm, hs = await prepare(client)
    session = (await client.post(L, json=session_body(c, group), headers=hm)).json()["data"]
    await client.patch(f"{L}/{session['id']}", json={"isCancelled": True}, headers=hm)
    # отменённый урок ученик не видит, ментор — видит
    assert (await client.get("/api/v1/live-sessions/me", headers=hs)).json()["data"] == []
    assert len((await client.get(L, headers=hm)).json()["data"]) == 1

    assert (await client.delete(f"{L}/{session['id']}", headers=hm)).status_code == 200
    assert (await client.get(L, headers=hm)).json()["data"] == []
