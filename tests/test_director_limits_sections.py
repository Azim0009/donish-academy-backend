"""Безопасность, этапы 1–2 (аудит 2026-12-17).

1. Директор: проверяются ВСЕ роли человека; офлайн-партнёра директор ведёт (пароль, блок),
   но удаляет и меняет роли только SuperAdmin; SuperAdmin получает уведомление.
2. Выключенный раздел / функция филиала закрыты и на бэкенде, а не только в меню.
"""

from sqlalchemy import update

from app.core.database import SessionLocal
from app.modules.branches.models import Branch
from tests.conftest import bearer, login, make_branch, make_user

D = "/api/v1/director/users"


async def test_director_and_offline_partner(client):
    await make_user("superadmin@donish.tj", "super_admin")
    hs = bearer((await login(client, "superadmin")).json()["data"]["accessToken"])
    branch = await make_branch()
    await make_user("director@donish.tj", "director", branch=branch)
    hd = bearer((await login(client, "director")).json()["data"]["accessToken"])
    body = {"name": "Фарид", "phone": "+992 90 111 11 11", "login": "farid", "password": "secret123",
            "specialty": "UI/UX", "sharePercent": 40, "mode": "offline", "branchId": str(branch.id)}
    partner = (await client.post("/api/v1/superadmin/partners", json=body, headers=hs)).json()["data"]
    uid = partner["userId"]

    # пароль меняет директор — SuperAdmin в курсе
    res = await client.patch(f"{D}/{uid}", json={"password": "newpass123"}, headers=hd)
    assert res.status_code == 200, res.text
    notes = (await client.get("/api/v1/notifications", headers=hs)).json()["data"]
    assert notes[0]["title"] == "Партнёр Фарид: новый пароль"
    # блок — тоже можно и тоже с уведомлением
    assert (await client.patch(f"{D}/{uid}/block", headers=hd)).status_code == 200
    notes = (await client.get("/api/v1/notifications", headers=hs)).json()["data"]
    assert notes[0]["title"] == "Партнёр Фарид: заблокирован"
    # удалить и поменять роли — только SuperAdmin
    assert (await client.delete(f"{D}/{uid}", headers=hd)).status_code == 403
    res = await client.patch(f"{D}/{uid}/access", json={"roles": ["administrator"]}, headers=hd)
    assert res.status_code == 403


async def test_director_cannot_touch_online_partner_or_codirector(client):
    branch = await make_branch()
    await make_user("director@donish.tj", "director", branch=branch)
    hd = bearer((await login(client, "director")).json()["data"]["accessToken"])
    # ментор с доп. ролью «директор» — его меняет только SuperAdmin
    ali = await make_user("ali@donish.tj", "mentor", extra_roles=("director",), branch=branch)
    res = await client.patch(f"{D}/{ali.id}", json={"password": "newpass123"}, headers=hd)
    assert res.status_code == 403
    # онлайн-партнёр без филиала — не виден директору
    online = await make_user("online.p@donish.tj", "partner")
    assert (await client.patch(f"{D}/{online.id}", json={"name": "Хасан"}, headers=hd)).status_code == 403


async def test_disabled_section_closed_on_backend(client):
    branch = await make_branch()
    await make_user("director@donish.tj", "director", branch=branch)
    hd = bearer((await login(client, "director")).json()["data"]["accessToken"])
    admin = await make_user("administrator@donish.tj", "administrator", branch=branch)
    ha = bearer((await login(client, "administrator")).json()["data"]["accessToken"])
    assert (await client.get("/api/v1/administrator/payments", headers=ha)).status_code == 200

    # директор выключил «Оплаты» — меню пропало, и API тоже закрыт
    res = await client.patch(f"{D}/{admin.id}/access", json={"roles": [], "deniedSections": ["administrator.payments"]}, headers=hd)
    assert res.status_code == 200, res.text
    res = await client.get("/api/v1/administrator/payments", headers=ha)
    assert res.status_code == 403 and res.json()["error"]["code"] == "SECTION_DISABLED"
    # другие разделы работают
    assert (await client.get("/api/v1/administrator/students", headers=ha)).status_code == 200


async def test_branch_feature_off_closes_api(client):
    branch = await make_branch()
    await make_user("director@donish.tj", "director", branch=branch)
    hd = bearer((await login(client, "director")).json()["data"]["accessToken"])
    assert (await client.get("/api/v1/director/groups", headers=hd)).status_code == 200
    # SuperAdmin выключил филиалу функцию «Группы»
    async with SessionLocal() as db:
        await db.execute(update(Branch).where(Branch.id == branch.id).values(features=["courses"]))
        await db.commit()
    assert (await client.get("/api/v1/director/groups", headers=hd)).status_code == 403
    assert (await client.get("/api/v1/director/tracks", headers=hd)).status_code == 200


async def test_student_phone_change_must_be_unique(client):
    """Этап 4: ученик входит по 9 цифрам телефона — чужой номер поставить нельзя (и в другом филиале)."""
    b1, b2 = await make_branch("Душанбе"), await make_branch("Худжанд")
    await make_user("director@donish.tj", "director", branch=b1)
    hd = bearer((await login(client, "director")).json()["data"]["accessToken"])
    await make_user(None, "student", phone="+992 90 123 45 67", branch=b2)
    mine = await make_user(None, "student", phone="+992 93 000 00 01", branch=b1)

    res = await client.patch(f"{D}/{mine.id}", json={"phone": "901234567"}, headers=hd)
    assert res.status_code == 409 and "phone" in res.json()["error"]["fields"]
    # свой же номер в другом виде — можно
    res = await client.patch(f"{D}/{mine.id}", json={"phone": "+992 930 000 001"}, headers=hd)
    assert res.status_code == 200, res.text


async def test_director_without_branch_sees_nothing(client):
    """Директор без филиала (ошибка настройки) не видит курсы всех филиалов."""
    await make_user("director@donish.tj", "director")
    hd = bearer((await login(client, "director")).json()["data"]["accessToken"])
    assert (await client.get("/api/v1/director/tracks", headers=hd)).status_code == 403
    assert (await client.get("/api/v1/partner-review", headers=hd)).status_code == 403


async def test_director_students_paged(client):
    """Ученики директора по страницам; без page — весь список (для форм)."""
    branch = await make_branch()
    await make_user("director@donish.tj", "director", branch=branch)
    hd = bearer((await login(client, "director")).json()["data"]["accessToken"])
    for i in range(3):
        await make_user(None, "student", phone=f"+992 93 100 00 0{i}", branch=branch)
    res = (await client.get(D, params={"role": "student", "page": 1, "pageSize": 2}, headers=hd)).json()
    assert len(res["data"]) == 2 and res["meta"]["total"] == 3
    res = (await client.get(D, params={"role": "student", "page": 2, "pageSize": 2}, headers=hd)).json()
    assert len(res["data"]) == 1
    assert len((await client.get(D, params={"role": "student"}, headers=hd)).json()["data"]) == 3
