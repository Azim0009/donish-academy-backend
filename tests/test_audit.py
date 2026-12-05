"""Задача 3.4 — журнал аудита."""

from tests.conftest import bearer, login, make_branch, make_user
from tests.test_branches import BRANCH

A = "/api/v1/superadmin/audit-logs"


async def super_admin(client) -> dict:
    await make_user("superadmin@donish.tj", "super_admin")
    return bearer((await login(client, "superadmin")).json()["data"]["accessToken"])


async def test_branch_actions_are_logged_with_ip(client):
    h = await super_admin(client)
    branch = (await client.post("/api/v1/superadmin/branches", json=BRANCH, headers=h)).json()["data"]
    await client.patch(
        f"/api/v1/superadmin/branches/{branch['id']}/status", json={"status": "active"}, headers=h
    )

    logs = (await client.get(A, headers=h)).json()["data"]
    # сначала новые
    assert [x["action"] for x in logs] == ["ChangeStatus", "Create", "Login"]
    assert logs[0]["description"] == "Статус филиала «Худжанд»: черновик → активен"
    assert logs[0]["userName"] == "Тест"
    assert logs[0]["userRole"] == "super_admin"
    assert logs[0]["branchName"] == "Худжанд"
    assert logs[0]["ipAddress"] == "127.0.0.1"

    # история филиала в его карточке
    detail = (await client.get(f"/api/v1/superadmin/branches/{branch['id']}", headers=h)).json()
    assert len(detail["data"]["audit"]) == 2


async def test_filters(client):
    h = await super_admin(client)
    await client.post("/api/v1/superadmin/branches", json=BRANCH, headers=h)
    res = await client.get(A, params={"action": "Create"}, headers=h)
    assert [x["action"] for x in res.json()["data"]] == ["Create"]
    res = await client.get(A, params={"search": "худжанд"}, headers=h)
    assert len(res.json()["data"]) == 1
    res = await client.get(A, params={"action": "all"}, headers=h)
    assert len(res.json()["data"]) == 2


async def test_director_actions_logged_and_history_kept_after_delete(client):
    branch = await make_branch()
    await make_user("director@donish.tj", "director", branch=branch)
    hd = bearer((await login(client, "director")).json()["data"]["accessToken"])
    mentor = await make_user("mentor@donish.tj", "mentor", branch=branch)
    await client.patch(f"/api/v1/director/users/{mentor.id}/block", headers=hd)
    await client.delete(f"/api/v1/director/users/{mentor.id}", headers=hd)

    h = await super_admin(client)
    logs = (await client.get(A, params={"action": "Block"}, headers=h)).json()["data"]
    assert logs[0]["description"] == "Заблокирован: Тест"
    assert logs[0]["branchName"] == "Душанбе"
    # удалённый человек пропал из базы, а запись о нём осталась
    logs = (await client.get(A, params={"action": "Delete"}, headers=h)).json()["data"]
    assert logs[0]["description"] == "Удалён пользователь: Тест (mentor)"


async def test_student_login_not_logged_and_failed_action_not_logged(client):
    branch = await make_branch()
    await make_user(None, "student", phone="+992900000001", branch=branch)
    await login(client, "900000001")
    h = await super_admin(client)
    # неудачное действие (филиала нет → 404) — записи нет
    res = await client.patch(
        "/api/v1/superadmin/branches/00000000-0000-0000-0000-000000000000/status",
        json={"status": "active"},
        headers=h,
    )
    assert res.status_code == 404
    logs = (await client.get(A, headers=h)).json()["data"]
    assert [x["action"] for x in logs] == ["Login"]  # только вход SuperAdmin


async def test_only_super_admin(client):
    branch = await make_branch()
    await make_user("director@donish.tj", "director", branch=branch)
    hd = bearer((await login(client, "director")).json()["data"]["accessToken"])
    assert (await client.get(A, headers=hd)).status_code == 403
