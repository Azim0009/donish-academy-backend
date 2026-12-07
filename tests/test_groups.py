"""Задача 4.4 — группы: директор создаёт, ментор видит свои, ученик — свою."""

from tests.conftest import bearer, login, make_branch, make_user
from tests.test_progress import setup as course_setup

G = "/api/v1/director/groups"


async def staff(client, email, role, branch, **kw):
    user = await make_user(email, role, branch=branch, **kw)
    h = bearer((await login(client, email.split("@")[0])).json()["data"]["accessToken"])
    return user, h


async def world(client):
    """Включённый курс + директор и ментор филиала «Душанбе»."""
    c = await course_setup(client, with_quiz=False)  # курс, ученик 900000001
    from sqlalchemy import select

    from app.core.database import SessionLocal
    from app.modules.branches.models import Branch

    async with SessionLocal() as db:
        branch = (await db.execute(select(Branch))).scalars().first()
    director = bearer((await login(client, "director")).json()["data"]["accessToken"])
    mentor, hm = await staff(client, "mentor@donish.tj", "mentor", branch)
    return c, branch, director, mentor, hm


async def test_director_creates_group_mentor_sees_it(client):
    c, branch, hd, mentor, hm = await world(client)
    body = {"name": "FS-01", "mentorId": str(mentor.id), "schedule": "Пн/Ср/Пт 14:00", "capacity": 2,
            "format": "online"}
    res = await client.post(G, json=body, headers=hd)
    assert res.status_code == 201, res.text
    group = res.json()["data"]
    assert group["trackTitle"] == "Fullstack + AI"
    assert group["mentorName"] == "Тест"
    assert group["room"] is None

    groups = (await client.get("/api/v1/mentor/groups", headers=hm)).json()["data"]
    assert [x["name"] for x in groups] == ["FS-01"]


async def test_offline_needs_room_and_mentor_of_own_branch(client):
    c, branch, hd, mentor, hm = await world(client)
    res = await client.post(G, json={"name": "FS-02", "format": "offline"}, headers=hd)
    assert res.status_code == 422
    assert res.json()["error"]["message"] == "Для офлайн-группы укажите кабинет или адрес"

    other = await make_branch("Худжанд")
    stranger = await make_user("m2@donish.tj", "mentor", branch=other)
    res = await client.post(G, json={"name": "FS-02", "mentorId": str(stranger.id)}, headers=hd)
    assert res.status_code == 422
    assert "mentorId" in res.json()["error"]["fields"]


async def test_students_in_group_and_capacity(client):
    c, branch, hd, mentor, hm = await world(client)
    group = (await client.post(G, json={"name": "FS-01", "mentorId": str(mentor.id), "capacity": 1}, headers=hd)).json()["data"]

    body = {"name": "Новый Ученик", "phone": "+992 90 555 55 55", "role": "student", "password": "secret123",
            "groupId": group["id"]}
    res = await client.post("/api/v1/director/users", json=body, headers=hd)
    assert res.status_code == 201, res.text
    assert res.json()["data"]["groupName"] == "FS-01"

    # мест больше нет
    res = await client.post("/api/v1/director/users", json={**body, "phone": "+992 90 666 66 66"}, headers=hd)
    assert res.status_code == 409

    detail = (await client.get(f"{G}/{group['id']}", headers=hd)).json()["data"]
    assert [m["name"] for m in detail["members"]] == ["Новый Ученик"]
    users = (await client.get("/api/v1/director/users", params={"groupId": group["id"]}, headers=hd)).json()["data"]
    assert len(users) == 1

    # ментор видит ученика и его прогресс
    mg = (await client.get(f"/api/v1/mentor/groups/{group['id']}", headers=hm)).json()["data"]
    member = mg["members"][0]
    assert member["progress"] == 0
    assert member["currentModule"] == "Месяц 1"
    st = (await client.get(f"/api/v1/mentor/students/{member['id']}", headers=hm)).json()["data"]
    assert [m["title"] for m in st["modules"]] == ["Месяц 1", "Месяц 2"]

    # ученик видит свою группу
    hs = bearer((await login(client, "905555555", "secret123")).json()["data"]["accessToken"])
    my = (await client.get("/api/v1/progress/group", headers=hs)).json()["data"]
    assert my["name"] == "FS-01"
    assert my["mentorName"] == "Тест"


async def test_mentor_only_own_groups_and_ai_toggle(client):
    c, branch, hd, mentor, hm = await world(client)
    other, ho = await staff(client, "m2@donish.tj", "mentor", branch)
    group = (await client.post(G, json={"name": "FS-01", "mentorId": str(mentor.id)}, headers=hd)).json()["data"]

    assert (await client.get(f"/api/v1/mentor/groups/{group['id']}", headers=ho)).status_code == 403

    res = await client.patch(f"/api/v1/mentor/groups/{group['id']}/ai", json={"aiMentor": True}, headers=hm)
    assert res.json()["data"]["aiMentor"] is True
    assert res.json()["data"]["aiHintsOnly"] is True

    dash = (await client.get("/api/v1/mentor/dashboard", headers=hm)).json()["data"]
    assert dash["groupsCount"] == 1


async def test_change_format(client):
    c, branch, hd, mentor, hm = await world(client)
    group = (await client.post(G, json={"name": "FS-01"}, headers=hd)).json()["data"]
    res = await client.patch(f"{G}/{group['id']}", json={"format": "offline", "room": "Кабинет 3"}, headers=hd)
    assert res.json()["data"]["room"] == "Кабинет 3"
    res = await client.patch(f"{G}/{group['id']}", json={"format": "online", "room": "Кабинет 3"}, headers=hd)
    assert res.json()["data"]["room"] is None


async def test_director_cannot_open_other_branch_group(client):
    c, branch, hd, mentor, hm = await world(client)
    group = (await client.post(G, json={"name": "FS-01"}, headers=hd)).json()["data"]
    other = await make_branch("Худжанд")
    _, hd2 = await staff(client, "director2@donish.tj", "director", other)
    res = await client.get(f"{G}/{group['id']}", headers=hd2)
    assert res.json()["error"]["code"] == "BRANCH_ACCESS_DENIED"
