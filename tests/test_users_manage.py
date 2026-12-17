"""Задача 3.2 — директор управляет людьми своего филиала, SuperAdmin — всеми."""

from tests.conftest import bearer, login, make_branch, make_user

D = "/api/v1/director/users"
S = "/api/v1/superadmin/users"


async def director_headers(client, branch) -> dict:
    await make_user("director@donish.tj", "director", branch=branch)
    res = await login(client, "director")
    return bearer(res.json()["data"]["accessToken"])


async def test_director_creates_staff_who_can_login(client):
    branch = await make_branch()
    h = await director_headers(client, branch)
    body = {"name": "Али Валиев", "phone": "+992 93 000 00 01", "role": "mentor",
            "login": "ali.valiev", "password": "secret123"}
    res = await client.post(D, json=body, headers=h)
    assert res.status_code == 201, res.text
    user = res.json()["data"]
    assert user["email"] == "ali.valiev@donish.tj"
    assert user["branchId"] == str(branch.id)

    # логин занят
    res = await client.post(D, json=body, headers=h)
    assert res.json()["error"]["code"] == "EMAIL_ALREADY_EXISTS"

    # новый сотрудник входит
    res = await login(client, "ali.valiev", "secret123")
    assert res.status_code == 200
    assert res.json()["data"]["user"]["role"] == "mentor"


async def test_director_creates_student_by_phone(client):
    branch = await make_branch()
    h = await director_headers(client, branch)
    body = {"name": "Ученик Один", "phone": "+992 90 123 45 67", "role": "student",
            "password": "secret123"}
    res = await client.post(D, json=body, headers=h)
    assert res.status_code == 201
    assert res.json()["data"]["email"] is None

    # тот же телефон второй раз — нельзя (вход по телефону)
    res = await client.post(D, json=body, headers=h)
    assert res.status_code == 409
    assert res.json()["error"]["code"] == "CONFLICT"

    res = await login(client, "901234567", "secret123")
    assert res.status_code == 200


async def test_director_cannot_create_director(client):
    branch = await make_branch()
    h = await director_headers(client, branch)
    body = {"name": "Второй Директор", "phone": "+992 93 000 00 02", "role": "director",
            "login": "dir2", "password": "secret123"}
    res = await client.post(D, json=body, headers=h)
    assert res.status_code == 403


async def test_director_sees_only_own_branch(client):
    mine, other = await make_branch("Душанбе"), await make_branch("Худжанд")
    h = await director_headers(client, mine)
    await make_user("m1@donish.tj", "mentor", branch=mine)
    stranger = await make_user("m2@donish.tj", "mentor", branch=other)

    res = await client.get(D, params={"role": "staff"}, headers=h)
    emails = [u["email"] for u in res.json()["data"]]
    assert emails == ["m1@donish.tj"]

    # чужой филиал — нельзя ни смотреть, ни менять
    res = await client.get(f"{D}/{stranger.id}", headers=h)
    assert res.json()["error"]["code"] == "BRANCH_ACCESS_DENIED"
    res = await client.patch(f"{D}/{stranger.id}/block", headers=h)
    assert res.status_code == 403


async def test_staff_filter_counts_extra_roles(client):
    branch = await make_branch()
    h = await director_headers(client, branch)
    await make_user("admin@donish.tj", "administrator", extra_roles=("accountant",), branch=branch)
    res = await client.get(D, params={"role": "accountant"}, headers=h)
    assert [u["email"] for u in res.json()["data"]] == ["admin@donish.tj"]


async def test_block_kicks_user_out_immediately(client):
    branch = await make_branch()
    h = await director_headers(client, branch)
    mentor = await make_user("mentor@donish.tj", "mentor", branch=branch)
    mentor_token = (await login(client, "mentor")).json()["data"]["accessToken"]
    assert (await client.get("/api/v1/users/me", headers=bearer(mentor_token))).status_code == 200

    res = await client.patch(f"{D}/{mentor.id}/block", headers=h)
    assert res.json()["data"]["isBlocked"] is True
    # старый токен больше не работает
    assert (await client.get("/api/v1/users/me", headers=bearer(mentor_token))).status_code == 401
    # и войти нельзя
    assert (await login(client, "mentor")).json()["error"]["code"] == "ACCOUNT_BLOCKED"

    # повторное нажатие — разблокировать
    res = await client.patch(f"{D}/{mentor.id}/block", headers=h)
    assert res.json()["data"]["isBlocked"] is False
    assert (await login(client, "mentor")).status_code == 200


async def test_director_cannot_touch_other_director(client):
    branch = await make_branch()
    h = await director_headers(client, branch)
    other = await make_user("director2@donish.tj", "director", branch=branch)
    res = await client.patch(f"{D}/{other.id}/block", headers=h)
    assert res.status_code == 403


async def test_access_roles_and_sections(client):
    branch = await make_branch()
    h = await director_headers(client, branch)
    admin = await make_user("admin@donish.tj", "administrator", branch=branch)

    body = {"roles": ["administrator", "accountant"], "deniedSections": ["director.statistics"]}
    res = await client.patch(f"{D}/{admin.id}/access", json=body, headers=h)
    data = res.json()["data"]
    assert data["roles"] == ["administrator", "accountant"]
    assert data["deniedSections"] == ["director.statistics"]

    # снять доп. роль
    res = await client.patch(f"{D}/{admin.id}/access", json={"roles": [], "deniedSections": []}, headers=h)
    assert res.json()["data"]["roles"] == ["administrator"]

    # роль директора даёт только SuperAdmin
    res = await client.patch(f"{D}/{admin.id}/access", json={"roles": ["director"]}, headers=h)
    assert res.status_code == 403


async def test_update_person_and_new_password(client):
    branch = await make_branch()
    h = await director_headers(client, branch)
    mentor = await make_user("mentor@donish.tj", "mentor", branch=branch)
    res = await client.patch(
        f"{D}/{mentor.id}",
        json={"name": "Новое Имя", "phone": "+992 93 555 55 55", "password": "newpass123"},
        headers=h,
    )
    assert res.json()["data"]["name"] == "Новое Имя"
    assert (await login(client, "mentor")).status_code == 401
    assert (await login(client, "mentor", "newpass123")).status_code == 200


async def test_delete(client):
    branch = await make_branch()
    h = await director_headers(client, branch)
    mentor = await make_user("mentor@donish.tj", "mentor", branch=branch)
    res = await client.delete(f"{D}/{mentor.id}", headers=h)
    assert res.status_code == 200
    res = await client.get(f"{D}/{mentor.id}", headers=h)
    assert res.status_code == 404


async def test_super_admin_sees_everyone_and_filters(client):
    b1, b2 = await make_branch("Душанбе"), await make_branch("Худжанд")
    await make_user("superadmin@donish.tj", "super_admin")
    await make_user("m1@donish.tj", "mentor", branch=b1)
    await make_user("m2@donish.tj", "mentor", branch=b2)
    h = bearer((await login(client, "superadmin")).json()["data"]["accessToken"])

    res = await client.get(S, params={"role": "mentor"}, headers=h)
    assert len(res.json()["data"]) == 2
    res = await client.get(S, params={"role": "mentor", "branchId": str(b2.id)}, headers=h)
    assert [u["email"] for u in res.json()["data"]] == ["m2@donish.tj"]


async def test_super_admin_gives_director_role_but_not_to_self(client):
    branch = await make_branch()
    admin = await make_user("superadmin@donish.tj", "super_admin")
    mentor = await make_user("mentor@donish.tj", "mentor", branch=branch)
    h = bearer((await login(client, "superadmin")).json()["data"]["accessToken"])

    res = await client.patch(f"{S}/{mentor.id}/access", json={"roles": ["director"]}, headers=h)
    assert res.json()["data"]["roles"] == ["mentor", "director"]

    res = await client.delete(f"{S}/{admin.id}", headers=h)
    assert res.status_code == 403


async def test_director_cannot_open_superadmin_users(client):
    branch = await make_branch()
    h = await director_headers(client, branch)
    res = await client.get(S, headers=h)
    assert res.status_code == 403


async def test_director_gives_mentor_lesson_access(client):
    """Директор включает/выключает ментору доступ к созданию уроков; ментор видит это в /users/me."""
    branch = await make_branch()
    h = await director_headers(client, branch)
    mentor = await make_user("mentor@donish.tj", "mentor", branch=branch)
    hm = bearer((await login(client, "mentor")).json()["data"]["accessToken"])
    assert (await client.get("/api/v1/users/me", headers=hm)).json()["data"]["canCreateLessons"] is False

    res = await client.patch(f"{D}/{mentor.id}/lesson-access", json={"enabled": True}, headers=h)
    assert res.status_code == 200, res.text
    assert res.json()["data"]["canCreateLessons"] is True
    assert (await client.get("/api/v1/users/me", headers=hm)).json()["data"]["canCreateLessons"] is True
    # ментор получил уведомление
    notes = (await client.get("/api/v1/notifications", headers=hm)).json()["data"]
    assert notes[0]["title"] == "Вам дали доступ к созданию уроков"

    res = await client.patch(f"{D}/{mentor.id}/lesson-access", json={"enabled": False}, headers=h)
    assert res.json()["data"]["canCreateLessons"] is False


async def test_lesson_access_only_mentor_of_own_branch(client):
    branch, other = await make_branch(), await make_branch("Худжанд")
    h = await director_headers(client, branch)
    accountant = await make_user("acc@donish.tj", "accountant", branch=branch)
    stranger = await make_user("mentor2@donish.tj", "mentor", branch=other)

    res = await client.patch(f"{D}/{accountant.id}/lesson-access", json={"enabled": True}, headers=h)
    assert res.status_code == 422
    res = await client.patch(f"{D}/{stranger.id}/lesson-access", json={"enabled": True}, headers=h)
    assert res.status_code == 403
