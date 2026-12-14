"""Этап 6: администратор принимает оплату, квитанции, фото чека, долги за месяц."""

import base64

from tests.conftest import bearer, login, make_branch, make_user

A = "/api/v1/administrator"
# маленькая настоящая PNG-картинка 1×1
PNG = "data:image/png;base64," + base64.b64encode(
    bytes.fromhex(
        "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
        "1f15c4890000000d49444154789c63000100000500010d0a2db40000000049454e44ae426082"
    )
).decode()


async def world(client):
    branch = await make_branch()
    await make_user("administrator@donish.tj", "administrator", branch=branch)
    ha = bearer((await login(client, "administrator")).json()["data"]["accessToken"])
    student = await make_user(None, "student", phone="+992900000001", branch=branch)
    return branch, ha, student


async def test_accept_payment_and_month_table(client):
    branch, ha, student = await world(client)
    body = {"studentId": str(student.id), "month": "2026-12", "amount": 400, "method": "cash"}

    res = await client.post(f"{A}/payments", json=body, headers=ha)
    assert res.status_code == 201, res.text
    first = res.json()["data"]
    assert first["receiptNo"].startswith("DA-") and first["receiptNo"].endswith("-00001")
    assert first["checkPhoto"] is None and first["receivedByName"] == "Тест"
    # ученик получил уведомление с номером квитанции
    hs = bearer((await login(client, "900000001")).json()["data"]["accessToken"])
    notes = (await client.get("/api/v1/notifications", headers=hs)).json()["data"]
    assert notes[0]["title"] == "Оплата принята" and first["receiptNo"] in notes[0]["body"]

    table = (await client.get(f"{A}/payments", params={"month": "2026-12"}, headers=ha)).json()["data"]
    assert table["fee"] == 600
    [row] = table["rows"]
    assert row["paid"] == 400 and row["state"] == "partial"

    # доплата → оплачено, номер квитанции следующий
    res = await client.post(f"{A}/payments", json={**body, "amount": 200}, headers=ha)
    assert res.json()["data"]["receiptNo"].endswith("-00002")
    table = (await client.get(f"{A}/payments", params={"month": "2026-12"}, headers=ha)).json()["data"]
    assert table["rows"][0]["state"] == "paid" and table["collected"] == 600

    # другой месяц — не оплачено
    other = (await client.get(f"{A}/payments", params={"month": "2027-01"}, headers=ha)).json()["data"]
    assert other["rows"][0]["state"] == "unpaid"


async def test_transfer_needs_check_photo(client):
    branch, ha, student = await world(client)
    body = {"studentId": str(student.id), "month": "2026-12", "amount": 600, "method": "transfer"}

    res = await client.post(f"{A}/payments", json=body, headers=ha)
    assert res.status_code == 422
    # не картинка
    res = await client.post(f"{A}/payments", json={**body, "checkPhoto": "data:text/plain;base64,aGk="}, headers=ha)
    assert res.status_code == 422

    res = await client.post(f"{A}/payments", json={**body, "checkPhoto": PNG}, headers=ha)
    assert res.status_code == 201, res.text
    link = res.json()["data"]["checkPhoto"]
    assert link.startswith("/api/v1/files-private/checks/")

    # по временной ссылке фото открывается, а с подделанной подписью — нет
    assert (await client.get(link)).status_code == 200
    assert (await client.get(link[:-4] + "0000")).status_code == 403


async def test_only_own_branch_and_validation(client):
    branch, ha, student = await world(client)
    other_branch = await make_branch("Худжанд")
    stranger = await make_user(None, "student", phone="+992900000002", branch=other_branch)

    bad = {"studentId": str(stranger.id), "month": "2026-12", "amount": 600, "method": "cash"}
    assert (await client.post(f"{A}/payments", json=bad, headers=ha)).status_code == 404
    wrong = {"studentId": str(student.id), "month": "2026-13", "amount": 0, "method": "cash"}
    assert (await client.post(f"{A}/payments", json=wrong, headers=ha)).status_code == 422

    # ученик и ментор принимать оплату не могут
    hs = bearer((await login(client, "900000001")).json()["data"]["accessToken"])
    ok_body = {"studentId": str(student.id), "month": "2026-12", "amount": 600, "method": "cash"}
    assert (await client.post(f"{A}/payments", json=ok_body, headers=hs)).status_code == 403


async def test_administrator_students_and_dashboard(client):
    branch, ha, student = await world(client)
    body = {"name": "Новый Ученик", "phone": "+992 90 777 77 77", "password": "secret123"}
    res = await client.post(f"{A}/students", json=body, headers=ha)
    assert res.status_code == 201, res.text
    new_id = res.json()["data"]["id"]
    # тот же телефон второй раз — нельзя
    assert (await client.post(f"{A}/students", json=body, headers=ha)).status_code == 409

    found = (await client.get(f"{A}/students", params={"search": "Новый"}, headers=ha)).json()["data"]
    assert [u["id"] for u in found] == [new_id]

    res = await client.post(f"{A}/students/{new_id}/password", json={"password": "newpass123"}, headers=ha)
    assert res.status_code == 200
    assert (await login(client, "907777777", "newpass123")).status_code == 200

    dash = (await client.get(f"{A}/dashboard", headers=ha)).json()["data"]
    assert dash["studentsCount"] == 2 and dash["groupsCount"] == 0
    assert (await client.get(f"{A}/won-leads", headers=ha)).json()["data"] == []
