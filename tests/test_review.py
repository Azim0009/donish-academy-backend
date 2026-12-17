"""Этап D: директор принимает уроки ментора по модулям (месяцам) или возвращает с комментарием."""

from tests.conftest import bearer, login, make_branch, make_user
from tests.test_mentor_drafts import M, setup

D = "/api/v1/director"


async def send(client, c, hm):
    """Ментор: новый урок в «Месяц 1» + правка урока HTML, отправка на проверку."""
    draft = (await client.post(f"{M}/modules/{c['m1']['id']}/lessons", json={"title": "Flexbox"}, headers=hm)).json()["data"]
    await client.put(f"{M}/draft-lessons/{draft['id']}", json={**draft, "theoryContent": "## Flex"}, headers=hm)
    url = f"{M}/lessons/{c['l1']['id']}"
    lesson = (await client.get(url, headers=hm)).json()["data"]
    await client.put(url, json={**lesson, "theoryContent": "## HTML v2"}, headers=hm)
    assert (await client.post(f"{M}/tracks/{c['track']['id']}/submit", headers=hm)).json()["data"]["sent"] == 2
    return draft


async def test_queue_and_approve_month(client):
    c, hd, hm = await setup(client)
    draft = await send(client, c, hm)

    [track] = (await client.get(f"{D}/review", headers=hd)).json()["data"]
    [month] = track["modules"]
    assert month["title"] == "Месяц 1"
    assert sorted(i["kind"] for i in month["items"]) == ["edit", "new"]

    # директор смотрит правку: что прислал ментор и что сейчас у учеников
    edit = next(i for i in month["items"] if i["kind"] == "edit")
    view = (await client.get(f"{D}/review/lessons/{edit['id']}", headers=hd)).json()["data"]
    assert view["draft"]["theoryContent"] == "## HTML v2"
    assert view["current"]["theoryContent"] != "## HTML v2"

    res = await client.post(f"{D}/review/modules/{c['m1']['id']}/approve", headers=hd)
    assert res.status_code == 200, res.text
    assert res.json()["data"]["sent"] == 2

    # ученик видит новый урок и новую теорию
    mods = (await client.get(f"/api/v1/tracks/{c['track']['id']}/modules", headers=c["hst"])).json()["data"]
    assert [x["title"] for x in mods[0]["lessons"]] == ["HTML", "CSS", "Flexbox"]
    html = (await client.get(f"/api/v1/lessons/{c['l1']['id']}", headers=c["hst"])).json()["data"]
    assert html["theoryContent"] == "## HTML v2"
    # очередь пуста, ментор получил уведомление
    assert (await client.get(f"{D}/review", headers=hd)).json()["data"] == []
    notes = (await client.get("/api/v1/notifications", headers=hm)).json()["data"]
    assert notes[0]["title"] == "Принято: Месяц 1"
    assert draft["id"]


async def test_new_module_becomes_month(client):
    c, hd, hm = await setup(client)
    await client.post(f"{M}/tracks/{c['track']['id']}/modules", json={"title": "Месяц 3"}, headers=hm)
    [track] = (await client.get(f"{M}/course-builder", headers=hm)).json()["data"]
    new_module = track["modules"][-1]
    await client.post(f"{M}/modules/{new_module['id']}/lessons", json={"title": "Node.js"}, headers=hm)
    await client.post(f"{M}/tracks/{c['track']['id']}/submit", headers=hm)

    res = await client.post(f"{D}/review/modules/{new_module['id']}/approve", headers=hd)
    assert res.status_code == 200, res.text
    mods = (await client.get(f"/api/v1/tracks/{c['track']['id']}/modules", headers=c["hst"])).json()["data"]
    assert [m["title"] for m in mods] == ["Месяц 1", "Месяц 2", "Месяц 3"]
    assert [x["title"] for x in mods[2]["lessons"]] == ["Node.js"]


async def test_return_with_comment(client):
    c, hd, hm = await setup(client)
    await send(client, c, hm)
    res = await client.post(f"{D}/review/modules/{c['m1']['id']}/return", json={"comment": "Добавьте тест"}, headers=hd)
    assert res.status_code == 200, res.text
    # ученик ничего нового не видит
    mods = (await client.get(f"/api/v1/tracks/{c['track']['id']}/modules", headers=c["hst"])).json()["data"]
    assert [x["title"] for x in mods[0]["lessons"]] == ["HTML", "CSS"]
    # у ментора — «возвращён» с комментарием, можно отправить снова
    [track] = (await client.get(f"{M}/course-builder", headers=hm)).json()["data"]
    flex = next(x for x in track["modules"][0]["lessons"] if x["title"] == "Flexbox")
    assert flex["status"] == "returned" and flex["comment"] == "Добавьте тест"
    assert track["toSend"] == 2
    notes = (await client.get("/api/v1/notifications", headers=hm)).json()["data"]
    assert notes[0]["title"] == "Вернули на доработку: Месяц 1"


async def test_other_branch_director_cannot_review(client):
    c, hd, hm = await setup(client)
    await send(client, c, hm)
    other = await make_branch("Худжанд")
    await make_user("director2@donish.tj", "director", branch=other)
    h2 = bearer((await login(client, "director2")).json()["data"]["accessToken"])
    assert (await client.get(f"{D}/review", headers=h2)).json()["data"] == []
    assert (await client.post(f"{D}/review/modules/{c['m1']['id']}/approve", headers=h2)).status_code == 404
