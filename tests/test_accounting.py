"""Этап 8: журнал расходов → отчёт бухгалтера → директор; инвентаризация."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from tests.conftest import bearer, login, make_branch, make_user

ACC = "/api/v1/accountant"
TODAY = datetime.now(ZoneInfo("Asia/Dushanbe")).date()


async def person(client, email, role, branch):
    user = await make_user(email, role, branch=branch)
    return user, bearer((await login(client, email.split("@")[0])).json()["data"]["accessToken"])


async def test_expenses_report_review_and_lock(client):
    branch = await make_branch()
    director, hd = await person(client, "director@donish.tj", "director", branch)
    accountant, hacc = await person(client, "accountant@donish.tj", "accountant", branch)
    admin, ha = await person(client, "administrator@donish.tj", "administrator", branch)
    student = await make_user(None, "student", phone="+992900000001", branch=branch)

    # приход: администратор принял оплату сегодня
    pay = {"studentId": str(student.id), "month": TODAY.strftime("%Y-%m"), "amount": 600, "method": "cash"}
    assert (await client.post("/api/v1/administrator/payments", json=pay, headers=ha)).status_code == 201

    # сотрудники для зарплаты: директор первым
    emps = (await client.get(f"{ACC}/employees", headers=hacc)).json()["data"]
    assert emps[0]["role"] == "director"

    day = str(TODAY)
    salary = {"date": day, "category": "salary", "amount": 3000, "method": "cash", "employeeId": str(admin.id)}
    rent = {"date": day, "category": "rent", "amount": 5000, "method": "transfer", "description": "Аренда декабрь"}
    assert (await client.post(f"{ACC}/expenses", json=salary, headers=hacc)).status_code == 201
    res = await client.post(f"{ACC}/expenses", json=rent, headers=hacc)
    assert res.status_code == 201, res.text
    rent_id = res.json()["data"]["id"]
    # без описания и в будущем — нельзя
    assert (await client.post(f"{ACC}/expenses", json={**rent, "description": ""}, headers=hacc)).status_code == 422
    future = str(TODAY + timedelta(days=2))
    assert (await client.post(f"{ACC}/expenses", json={**rent, "date": future}, headers=hacc)).status_code == 422

    # отчёт собирается сам
    res = await client.post(f"{ACC}/reports", json={"dateFrom": day, "dateTo": day}, headers=hacc)
    assert res.status_code == 201, res.text
    report = res.json()["data"]
    assert report["income"] == 600 and report["paymentsCount"] == 1
    assert report["salaries"][0]["amount"] == 3000 and report["expenses"][0]["category"] == "rent"

    # отправка → директор видит → возвращает с комментарием
    res = await client.post(f"{ACC}/reports/{report['id']}/send", json={}, headers=hacc)
    assert res.json()["data"]["status"] == "sent"
    # период заперт: расход не изменить
    assert (await client.delete(f"{ACC}/expenses/{rent_id}", headers=hacc)).status_code == 409
    assert (await client.get(f"{ACC}/expenses", headers=hacc)).json()["data"][0]["locked"] is True

    lst = (await client.get("/api/v1/director/accountant-reports", headers=hd)).json()["data"]
    assert [x["id"] for x in lst] == [report["id"]]
    review = f"/api/v1/director/accountant-reports/{report['id']}/review"
    assert (await client.post(review, json={"accept": False}, headers=hd)).status_code == 422
    res = await client.post(review, json={"accept": False, "comment": "Нет чека аренды"}, headers=hd)
    assert res.json()["data"]["status"] == "returned"
    # вернули — снова можно менять
    assert (await client.delete(f"{ACC}/expenses/{rent_id}", headers=hacc)).status_code == 200

    await client.post(f"{ACC}/reports/{report['id']}/send", json={}, headers=hacc)
    res = await client.post(review, json={"accept": True}, headers=hd)
    assert res.json()["data"]["status"] == "accepted"
    assert res.json()["data"]["expenses"] == []  # аренду удалили до повторной отправки


async def test_inventory(client):
    branch = await make_branch()
    _, hacc = await person(client, "accountant@donish.tj", "accountant", branch)
    _, hm = await person(client, "mentor@donish.tj", "mentor", branch)
    item = {"name": "Ноутбук Lenovo", "category": "tech", "quantity": 2, "unitPrice": 7000,
            "location": "Кабинет 3", "status": "in_use", "purchasedAt": "2026-10-01"}
    r1 = (await client.post(f"{ACC}/inventory", json=item, headers=hacc)).json()["data"]
    r2 = (await client.post(f"{ACC}/inventory", json={**item, "name": "Стол"}, headers=hacc)).json()["data"]
    assert (r1["invNo"], r2["invNo"]) == ("INV-0001", "INV-0002")
    assert (await client.post(f"{ACC}/inventory", json={**item, "quantity": 0}, headers=hacc)).status_code == 422

    res = await client.patch(f"{ACC}/inventory/{r2['id']}", json={"status": "repair"}, headers=hacc)
    assert res.json()["data"]["status"] == "repair"

    # сверка: надо отметить все
    assert (await client.post(f"{ACC}/inventory/checks", json={"results": {r1["id"]: True}}, headers=hacc)).status_code == 422
    res = await client.post(f"{ACC}/inventory/checks", json={"results": {r1["id"]: True, r2["id"]: False}}, headers=hacc)
    check = res.json()["data"]
    assert check["found"] == 1 and check["missing"][0]["invNo"] == "INV-0002"
    data = (await client.get(f"{ACC}/inventory", headers=hacc)).json()["data"]
    assert data["items"][1]["lastCheck"]["found"] is False and len(data["checks"]) == 1

    # ментор — нет доступа
    assert (await client.get(f"{ACC}/inventory", headers=hm)).status_code == 403
