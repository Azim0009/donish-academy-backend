"""Этап 8.2: отчёт директора → SuperAdmin, «Обзор» и статистика."""

from datetime import datetime
from zoneinfo import ZoneInfo

from tests.conftest import bearer, login, make_branch, make_user

TODAY = str(datetime.now(ZoneInfo("Asia/Dushanbe")).date())
D = "/api/v1/director"
S = "/api/v1/superadmin"


async def person(client, email, role, branch=None):
    user = await make_user(email, role, branch=branch)
    return user, bearer((await login(client, email.split("@")[0])).json()["data"]["accessToken"])


async def world(client):
    branch = await make_branch()
    _, hd = await person(client, "director@donish.tj", "director", branch)
    _, hs = await person(client, "superadmin@donish.tj", "super_admin")
    _, ha = await person(client, "administrator@donish.tj", "administrator", branch)
    student = await make_user(None, "student", phone="+992900000001", branch=branch)
    pay = {"studentId": str(student.id), "month": TODAY[:7], "amount": 600, "method": "cash"}
    assert (await client.post("/api/v1/administrator/payments", json=pay, headers=ha)).status_code == 201
    return branch, hd, hs


async def test_director_report_flow(client):
    branch, hd, hs = await world(client)
    res = await client.post(f"{D}/reports", json={"dateFrom": TODAY, "dateTo": TODAY}, headers=hd)
    assert res.status_code == 201, res.text
    rep = res.json()["data"]
    assert rep["income"] == 600 and rep["status"] == "draft"
    assert rep["metrics"]["students"] == 1 and rep["metrics"]["paidStudents"] == 1

    url = f"{D}/reports/{rep['id']}"
    # без текста не отправить
    assert (await client.post(f"{url}/send", headers=hd)).status_code == 422
    res = await client.put(url, json={"achievements": "Открыли группу", "expenses": [
        {"id": "e1", "category": "rent", "amount": 4000, "note": "Аренда"}]}, headers=hd)
    assert res.json()["data"]["expenses"][0]["amount"] == 4000
    assert (await client.post(f"{url}/refresh", headers=hd)).json()["data"]["income"] == 600

    # SuperAdmin черновик не видит
    assert (await client.get(f"{S}/reports", headers=hs)).json()["data"]["reports"] == []
    assert (await client.post(f"{url}/send", headers=hd)).json()["data"]["status"] == "sent"
    # отправленный не изменить
    assert (await client.put(url, json={"plans": "x"}, headers=hd)).status_code == 409

    data = (await client.get(f"{S}/reports", params={"month": TODAY[:7]}, headers=hs)).json()["data"]
    assert [r["id"] for r in data["reports"]] == [rep["id"]] and data["missing"] == []
    one = (await client.get(f"{S}/reports/{rep['id']}", headers=hs)).json()["data"]
    assert one["previous"] is None

    review = f"{S}/reports/{rep['id']}/review"
    assert (await client.post(review, json={"decision": "returned"}, headers=hs)).status_code == 422
    res = await client.post(review, json={"decision": "accepted"}, headers=hs)
    assert res.json()["data"]["status"] == "accepted"
    assert (await client.post(review, json={"decision": "accepted"}, headers=hs)).status_code == 409
    notes = (await client.get("/api/v1/notifications", headers=hd)).json()["data"]
    assert notes[0]["title"] == "Отчёт принят"


async def test_dashboards_and_statistics(client):
    branch, hd, hs = await world(client)
    dash = (await client.get(f"{D}/dashboard", params={"period": 7}, headers=hd)).json()["data"]
    assert dash["kpi"]["revenue"]["value"] == 600 and dash["kpi"]["students"]["value"] == 1
    assert dash["branchName"] == "Душанбе"
    stats = (await client.get(f"{D}/statistics", headers=hd)).json()["data"]
    assert len(stats["daily"]) == 30 and stats["activeStudents"] == 1

    sdash = (await client.get(f"{S}/dashboard", params={"period": 30}, headers=hs)).json()["data"]
    assert sdash["kpi"]["revenue"]["value"] == 600 and sdash["ranking"][0]["name"] == "Душанбе"
    fin = (await client.get(f"{S}/finance", params={"period": 30}, headers=hs)).json()["data"]
    assert fin["total"] == 600 and fin["paidShare"] == 100 and len(fin["daily"]) == 30
    gstats = (await client.get(f"{S}/statistics", headers=hs)).json()["data"]
    assert gstats["totals"]["students"] == 1 and len(gstats["growth"]) == 12

    # директору — нет доступа к сети
    assert (await client.get(f"{S}/finance", headers=hd)).status_code == 403


async def test_staff_home(client):
    branch = await make_branch()
    await person(client, "director@donish.tj", "director", branch)
    _, hc = await person(client, "cleaner@donish.tj", "cleaner", branch)
    home = (await client.get("/api/v1/staff/home", headers=hc)).json()["data"]
    assert home["branch"]["name"] == "Душанбе" and home["contacts"][0]["role"] == "director"
