"""Этап 9.1: договоры сотрудников и настройки платформы."""

from tests.conftest import bearer, login, make_branch, make_user

D = "/api/v1/director"
S = "/api/v1/superadmin"


async def person(client, email, role, branch=None):
    user = await make_user(email, role, branch=branch)
    return user, bearer((await login(client, email.split("@")[0])).json()["data"]["accessToken"])


async def test_contract_created_with_new_mentor(client):
    branch = await make_branch()
    _, hd = await person(client, "director@donish.tj", "director", branch)
    _, hs = await person(client, "superadmin@donish.tj", "super_admin")

    # директор меняет шаблон ментора — новые договоры по новому тексту
    tpls = (await client.get(f"{D}/contract-templates", headers=hd)).json()["data"]
    assert sorted(t["role"] for t in tpls) == ["administrator", "mentor"]
    mentor_tpl = next(t for t in tpls if t["role"] == "mentor")
    body = "Договор с {{fullName}}, филиал {{branch}}, телефон {{phone}}. Текст договора."
    res = await client.put(f"{D}/contract-templates/{mentor_tpl['id']}", json={"title": "Договор ментора", "body": body}, headers=hd)
    assert res.status_code == 200, res.text

    # шаблон директора меняет только SuperAdmin
    all_tpls = (await client.get(f"{S}/contract-templates", headers=hs)).json()["data"]
    director_tpl = next(t for t in all_tpls if t["role"] == "director")
    assert (await client.put(f"{D}/contract-templates/{director_tpl['id']}", json={"title": "x" * 5, "body": body}, headers=hd)).status_code == 403

    new = {"name": "Акмал Ментор", "login": "akmal", "phone": "+992 90 123 45 67",
           "role": "mentor", "password": "secret123"}
    assert (await client.post(f"{D}/users", json=new, headers=hd)).status_code == 201, "ментор не создан"

    contracts = (await client.get(f"{D}/contracts", headers=hd)).json()["data"]
    [c] = contracts
    assert c["userName"] == "Акмал Ментор" and c["title"] == "Договор ментора"
    assert "Акмал Ментор" in c["body"] and "Душанбе" in c["body"] and "{{" not in c["body"]

    # SuperAdmin видит все договоры, фильтр по роли
    assert len((await client.get(f"{S}/contracts", params={"role": "mentor"}, headers=hs)).json()["data"]) == 1
    assert (await client.get(f"{S}/contracts", params={"role": "director"}, headers=hs)).json()["data"] == []


async def test_settings(client):
    _, hs = await person(client, "superadmin@donish.tj", "super_admin")
    data = (await client.get(f"{S}/settings", headers=hs)).json()["data"]
    assert data["platformName"] == "Donish Academy" and data["passwordMinLength"] == 8
    res = await client.put(f"{S}/settings", json={**data, "sessionDays": 30, "maintenanceMode": True}, headers=hs)
    assert res.status_code == 200, res.text
    assert (await client.get(f"{S}/settings", headers=hs)).json()["data"]["sessionDays"] == 30
    assert (await client.put(f"{S}/settings", json={**data, "supportEmail": "нет"}, headers=hs)).status_code == 422
