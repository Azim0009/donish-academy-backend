"""Этап 7: задачи, лиды, уведомления."""

from tests.conftest import bearer, login, make_branch, make_user

T = "/api/v1/tasks"
L = "/api/v1/leads"
N = "/api/v1/notifications"


async def person(client, email, role, branch):
    user = await make_user(email, role, branch=branch)
    return user, bearer((await login(client, email.split("@")[0])).json()["data"]["accessToken"])


async def test_task_flow_with_notifications(client):
    branch = await make_branch()
    director, hd = await person(client, "director@donish.tj", "director", branch)
    cleaner, hc = await person(client, "cleaner@donish.tj", "cleaner", branch)

    # кому директор может ставить задачи
    assert [a["id"] for a in (await client.get(f"{T}/assignees", headers=hd)).json()["data"]] == [str(cleaner.id)]
    # уборщик задачи не ставит
    assert (await client.get(f"{T}/assignees", headers=hc)).json()["data"] == []

    res = await client.post(T, json={"title": "Помыть кабинет 3", "priority": "high", "assigneeId": str(cleaner.id)}, headers=hd)
    assert res.status_code == 201, res.text
    task = res.json()["data"]
    assert task["status"] == "todo" and task["assigneeRole"] == "cleaner" and task["branchName"] == "Душанбе"

    # исполнителю пришло уведомление
    notes = (await client.get(N, headers=hc)).json()["data"]
    assert notes[0]["title"] == "Новая задача" and notes[0]["link"].startswith("/cleaner/tasks?scope=mine&task=")

    url = f"{T}/{task['id']}"
    # исполнитель не закрывает задачу и не меняет название
    assert (await client.patch(url, json={"status": "done"}, headers=hc)).status_code == 403
    assert (await client.patch(url, json={"title": "x"}, headers=hc)).status_code == 403
    res = await client.patch(url, json={"status": "review"}, headers=hc)
    assert res.json()["data"]["status"] == "review"
    assert (await client.get(N, headers=hd)).json()["data"][0]["title"] == "Задача выполнена — проверьте"

    # комментарий
    res = await client.post(f"{url}/comments", json={"text": "Готово, проверьте"}, headers=hc)
    assert res.json()["data"]["comments"][0]["text"] == "Готово, проверьте"

    # директор закрывает
    assert (await client.patch(url, json={"status": "done"}, headers=hd)).json()["data"]["status"] == "done"
    lists = (await client.get(T, params={"scope": "mine"}, headers=hc)).json()["data"]
    assert len(lists["tasks"]) == 1 and lists["me"]["role"] == "cleaner"

    # прочитать всё
    await client.post(f"{N}/read-all", headers=hc)
    assert all(n["isRead"] for n in (await client.get(N, headers=hc)).json()["data"])

    # удалить может только поставивший
    assert (await client.delete(url, headers=hc)).status_code == 403
    assert (await client.delete(url, headers=hd)).status_code == 200


async def test_task_other_branch_forbidden(client):
    b1 = await make_branch()
    b2 = await make_branch("Худжанд")
    _, hd = await person(client, "director@donish.tj", "director", b1)
    stranger, _ = await person(client, "cleaner@donish.tj", "cleaner", b2)
    res = await client.post(T, json={"title": "x", "assigneeId": str(stranger.id)}, headers=hd)
    assert res.status_code == 403


async def test_lead_funnel_to_student(client):
    branch = await make_branch()
    sales, hs = await person(client, "sales@donish.tj", "sales", branch)
    admin, ha = await person(client, "administrator@donish.tj", "administrator", branch)

    body = {"name": "Фарход", "phone": "+992 93 111 22 33", "source": "instagram", "course": "", "comment": "Хочет вечером"}
    res = await client.post(L, json=body, headers=hs)
    assert res.status_code == 201, res.text
    lead = res.json()["data"]
    assert lead["assignedToName"] == "Тест" and lead["course"] == "Fullstack + AI"
    assert lead["notes"][0]["text"] == "Хочет вечером"
    # тот же телефон — дубль
    assert (await client.post(L, json=body, headers=hs)).status_code == 409

    url = f"{L}/{lead['id']}"
    # пробный урок без времени и отказ без причины — нельзя
    assert (await client.patch(url, json={"status": "trial"}, headers=hs)).status_code == 422
    assert (await client.patch(url, json={"status": "lost"}, headers=hs)).status_code == 422
    res = await client.patch(url, json={"status": "trial", "trialAt": "2026-12-20T10:00:00+05:00"}, headers=hs)
    assert res.json()["data"]["notes"][-1]["kind"] == "status"

    res = await client.patch(url, json={"status": "won"}, headers=hs)
    assert res.json()["data"]["status"] == "won"
    # администратору пришло уведомление и заявка в «записались»
    assert (await client.get(N, headers=ha)).json()["data"][0]["title"] == "Новый ученик от отдела продаж"
    won = (await client.get("/api/v1/administrator/won-leads", headers=ha)).json()["data"]
    assert [x["id"] for x in won] == [lead["id"]]

    # администратор создаёт аккаунт по заявке — заявка уходит из списка
    student = {"name": "Фарход", "phone": "+992 93 111 22 33", "password": "secret123", "leadId": lead["id"]}
    assert (await client.post("/api/v1/administrator/students", json=student, headers=ha)).status_code == 201
    assert (await client.get("/api/v1/administrator/won-leads", headers=ha)).json()["data"] == []

    stats = (await client.get(f"{L}/stats", headers=hs)).json()["data"]
    assert stats["byStatus"]["won"] == 1 and stats["conversion"] == 100

    # заметка о звонке
    res = await client.post(f"{url}/notes", json={"text": "Позвонил", "kind": "call"}, headers=hs)
    assert res.json()["data"]["notes"][-1]["kind"] == "call"


async def test_leads_access(client):
    b1 = await make_branch()
    b2 = await make_branch("Худжанд")
    _, hs = await person(client, "sales@donish.tj", "sales", b1)
    _, hs2 = await person(client, "sales2@donish.tj", "sales", b2)
    _, hm = await person(client, "mentor@donish.tj", "mentor", b1)
    lead = (await client.post(L, json={"name": "Али", "phone": "+992 93 000 00 01", "source": "call"}, headers=hs)).json()["data"]
    assert (await client.get(L, headers=hm)).status_code == 403
    assert (await client.get(L, headers=hs2)).json()["data"] == []
    assert (await client.patch(f"{L}/{lead['id']}", json={"status": "contacted"}, headers=hs2)).status_code == 404


async def test_leads_paged_and_filtered_in_db(client):
    """Этап 6: лиды по страницам, фильтр и поиск в базе, счётчики — GROUP BY."""
    from tests.conftest import make_branch as _branch
    branch = await _branch()
    await make_user("sales@donish.tj", "sales", branch=branch)
    hs = bearer((await login(client, "sales")).json()["data"]["accessToken"])
    for i in range(7):
        res = await client.post(L, json={"name": f"Лид {i}", "phone": f"+992 93 000 00 1{i}", "source": "call"}, headers=hs)
        assert res.status_code == 201, res.text
    # тот же телефон в другом виде — повтор
    assert (await client.post(L, json={"name": "Дубль", "phone": "930000010", "source": "call"}, headers=hs)).status_code == 409

    res = (await client.get(L, params={"pageSize": 5}, headers=hs)).json()
    assert len(res["data"]) == 5 and res["meta"]["total"] == 7
    res = (await client.get(L, params={"pageSize": 5, "page": 2}, headers=hs)).json()
    assert len(res["data"]) == 2
    res = (await client.get(L, params={"search": "Лид 3"}, headers=hs)).json()
    assert [x["name"] for x in res["data"]] == ["Лид 3"]
    assert (await client.get(L, params={"status": "won"}, headers=hs)).json()["data"] == []
    assert len((await client.get(L, params={"status": "active"}, headers=hs)).json()["data"]) == 7
    stats = (await client.get(f"{L}/stats", headers=hs)).json()["data"]
    assert stats["byStatus"]["new"] == 7 and stats["newToday"] == 7 and stats["bySource"]["call"] == 7
