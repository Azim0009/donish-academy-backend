"""Защита от подбора пароля: ступеньки 3 + 3 + 3 и снятие блока администратором/директором.

3 неверных пароля → блок 10 минут, ещё 3 → 10 минут, ещё 3 → 1 день.
Счётчик — на человека (любая запись логина = один ключ) и отдельно на IP.
"""

from app.core.redis import redis
from tests.conftest import PASSWORD, bearer, login, make_branch, make_user

API = "/api/v1"
WRONG = "wrong-pass1"


async def wrong(client, who: str, times: int) -> list[int]:
    return [(await login(client, who, WRONG)).status_code for _ in range(times)]


async def pass_time(key: str) -> None:
    """«Прошло 10 минут»: Redis сам удалил бы блок — в тесте удаляем руками."""
    await redis.delete(f"login_lock:{key}")


async def test_three_wrong_block_10_minutes(client):
    await make_user()
    assert await wrong(client, "director", 2) == [401, 401]
    third = await login(client, "director", WRONG)
    assert third.status_code == 429
    assert "мин" in third.json()["error"]["message"]
    # во время блока не пускает даже с верным паролем
    assert (await login(client, "director", PASSWORD)).status_code == 429
    ttl = await redis.ttl("login_lock:director@donish.tj")
    assert 0 < ttl <= 600


async def test_steps_10_10_then_one_day(client):
    await make_user()
    key = "director@donish.tj"
    assert await wrong(client, "director", 3) == [401, 401, 429]  # 1-я ступенька → 10 мин
    await pass_time(key)
    assert await wrong(client, "director", 3) == [401, 401, 429]  # 2-я → 10 мин
    assert 0 < await redis.ttl(f"login_lock:{key}") <= 600
    await pass_time(key)
    assert await wrong(client, "director", 3) == [401, 401, 429]  # 3-я → 1 день
    assert await redis.ttl(f"login_lock:{key}") > 23 * 3600
    res = await login(client, "director", PASSWORD)
    assert res.status_code == 429 and "ч" in res.json()["error"]["message"]


async def test_phone_variants_share_one_counter(client):
    """Пробелы, дефисы, +992 — один ученик и один счётчик."""
    await make_user(None, "student", phone="+992 900 11 12 22")
    codes = [
        (await login(client, v, WRONG)).status_code
        for v in ("900111222", "+992 900 111 222", "9-0-0-1-1-1-2-2-2")
    ]
    assert codes == [401, 401, 429]
    assert (await login(client, "1900111222", PASSWORD)).status_code == 429


async def test_staff_login_and_email_share_counter(client):
    await make_user()
    codes = [
        (await login(client, v, WRONG)).status_code
        for v in ("director", "Director", "director@donish.tj")
    ]
    assert codes == [401, 401, 429]


async def test_success_resets_everything(client):
    await make_user()
    key = "director@donish.tj"
    await wrong(client, "director", 3)
    await pass_time(key)
    await wrong(client, "director", 2)
    assert (await login(client, "director", PASSWORD)).status_code == 200
    # после правильного входа — снова первая ступенька (и счётчик блоков с нуля)
    assert await wrong(client, "director", 3) == [401, 401, 429]
    assert 0 < await redis.ttl(f"login_lock:{key}") <= 600


async def test_ip_limit_across_many_logins(client):
    """С одного IP — не больше 20 ошибок по любым логинам (перебор многих учеников)."""
    await make_user()
    for i in range(20):
        assert (await login(client, f"90000{i:04d}", WRONG)).status_code == 401
    assert (await login(client, "director", PASSWORD)).status_code == 429


async def test_administrator_sees_lock_and_unlocks_student(client):
    branch = await make_branch()
    await make_user("admin@donish.tj", "administrator", branch=branch)
    student = await make_user(None, "student", phone="+992 900 00 00 01", branch=branch)
    ha = bearer((await login(client, "admin")).json()["data"]["accessToken"])

    await wrong(client, "900000001", 3)
    rows = (await client.get(f"{API}/administrator/students", headers=ha)).json()["data"]
    row = next(r for r in rows if r["id"] == str(student.id))
    assert row["loginLockedUntil"] is not None

    res = await client.post(f"{API}/administrator/students/{student.id}/unlock", headers=ha)
    assert res.status_code == 200
    assert res.json()["data"]["loginLockedUntil"] is None
    assert (await login(client, "900000001")).status_code == 200


async def test_other_branch_cannot_unlock(client):
    a, b = await make_branch("Душанбе"), await make_branch("Худжанд")
    await make_user("admin@donish.tj", "administrator", branch=a)
    stranger = await make_user(None, "student", phone="+992 900 00 00 02", branch=b)
    ha = bearer((await login(client, "admin")).json()["data"]["accessToken"])
    res = await client.post(f"{API}/administrator/students/{stranger.id}/unlock", headers=ha)
    assert res.status_code == 404


async def test_new_password_from_administrator_unlocks(client):
    branch = await make_branch()
    await make_user("admin@donish.tj", "administrator", branch=branch)
    student = await make_user(None, "student", phone="+992 900 00 00 01", branch=branch)
    ha = bearer((await login(client, "admin")).json()["data"]["accessToken"])
    await wrong(client, "900000001", 3)
    body = {"password": "newpass123"}
    res = await client.post(f"{API}/administrator/students/{student.id}/password", json=body, headers=ha)
    assert res.status_code == 200
    assert (await login(client, "900000001", "newpass123")).status_code == 200


async def test_director_unlocks_staff(client):
    branch = await make_branch()
    await make_user("director@donish.tj", "director", branch=branch)
    mentor = await make_user("mentor@donish.tj", "mentor", branch=branch)
    hd = bearer((await login(client, "director")).json()["data"]["accessToken"])
    await wrong(client, "mentor", 3)
    card = (await client.get(f"{API}/director/users/{mentor.id}", headers=hd)).json()["data"]
    assert card["user"]["loginLockedUntil"] is not None
    assert (await client.post(f"{API}/director/users/{mentor.id}/unlock", headers=hd)).status_code == 200
    assert (await login(client, "mentor")).status_code == 200
