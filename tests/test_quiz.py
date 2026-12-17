"""Задача 4.2 — задания и тесты: правила сохранения и проверка ответов на сервере."""

from tests.conftest import bearer, login, make_branch, make_user
from tests.test_learning import build_course, headers

D = "/api/v1/director"


def question(text="Главный заголовок?", options=("<h1>", "<p>", "", ""), correct=0):
    return {"type": "single_choice", "question": text, "options": list(options), "correctAnswerIndex": correct}


async def setup(client):
    branch = await make_branch()
    hd = await headers(client, "director@donish.tj", "director", branch)
    c = await build_course(client, hd)
    lesson = (await client.get(f"{D}/lessons/{c['l1']['id']}", headers=hd)).json()["data"]
    return branch, hd, c, lesson


async def save(client, hd, lesson, **changes):
    return await client.put(f"{D}/lessons/{lesson['id']}", json={**lesson, **changes}, headers=hd)


async def test_empty_options_are_removed(client):
    _, hd, _, lesson = await setup(client)
    # правильный — 3-й вариант, перед ним пустой: после чистки он станет 2-м
    res = await save(client, hd, lesson, quiz=[question(options=["<p>", "", "<h1>", ""], correct=2)])
    assert res.status_code == 200, res.text
    q = res.json()["data"]["quiz"][0]
    assert q["options"] == ["<p>", "<h1>"]
    assert q["correctAnswerIndex"] == 1


async def test_bad_quiz_is_not_saved(client):
    _, hd, _, lesson = await setup(client)
    cases = [
        (question(text="  "), "введите текст вопроса"),
        (question(options=["<h1>", "", "", ""]), "минимум 2 варианта"),
        (question(correct=2), "отметьте правильный ответ"),  # 3-й вариант пустой
        (question(correct=None), "отметьте правильный ответ"),
        (question(options=["<h1>", "<h1>"]), "повторяются"),
    ]
    for bad, text in cases:
        res = await save(client, hd, lesson, quiz=[question(), bad])
        assert res.status_code == 422, bad
        assert "Вопрос 2" in res.json()["error"]["message"]
        assert text in res.json()["error"]["message"]
    # урок не изменился
    again = (await client.get(f"{D}/lessons/{lesson['id']}", headers=hd)).json()["data"]
    assert again["quiz"] == []


async def test_exercise_rules(client):
    _, hd, _, lesson = await setup(client)
    empty = {"type": "code", "title": "", "description": "", "criteria": [" "]}
    res = await save(client, hd, lesson, exercise=empty)
    ex = res.json()["data"]["exercise"]
    assert ex["title"] == "" and ex["description"] == ""  # пустое задание = задания нет
    mods = (await client.get(f"{D}/modules/{lesson['moduleId']}/lessons", headers=hd)).json()["data"]
    assert mods["module"]["lessons"][0]["hasExercise"] is False

    half = {"type": "code", "title": "Кнопка", "description": ""}
    res = await save(client, hd, lesson, exercise=half)
    assert res.status_code == 422
    assert res.json()["error"]["message"] == "Задание: опишите, что нужно сделать"


async def test_student_checks_quiz_on_server(client):
    branch, hd, c, lesson = await setup(client)
    quiz = [question(), question(text="Где стили?", options=["HTML", "CSS"], correct=1)]
    saved = (await save(client, hd, lesson, quiz=quiz)).json()["data"]["quiz"]
    q1, q2 = saved[0]["id"], saved[1]["id"]

    await make_user("superadmin@donish.tj", "super_admin")
    hs = bearer((await login(client, "superadmin")).json()["data"]["accessToken"])
    await client.patch(f"/api/v1/superadmin/tracks/{c['track']['id']}", json={"isActive": True}, headers=hs)
    await make_user(None, "student", phone="+992900000001", branch=branch)
    hst = bearer((await login(client, "900000001")).json()["data"]["accessToken"])

    # ученик не видит правильные ответы заранее
    seen = (await client.get(f"/api/v1/lessons/{lesson['id']}", headers=hst)).json()["data"]
    assert all(q["correctAnswerIndex"] is None for q in seen["quiz"])

    url = f"/api/v1/lessons/{lesson['id']}/quiz"
    res = (await client.post(url, json={"answers": {q1: 0, q2: 1}}, headers=hst)).json()["data"]
    assert res == {"score": 2, "total": 2, "passed": True, "right": {q1: True, q2: True}, "correct": {q1: 0, q2: 1}}

    res = (await client.post(url, json={"answers": {q1: 0, q2: 0}}, headers=hst)).json()["data"]
    assert res["score"] == 1
    assert res["passed"] is False  # 50 % < 60 %
    # не сдал — ключ ответов не отдаём, только «верно/неверно» по вопросам
    assert res["correct"] == {} and res["right"] == {q1: True, q2: False}

    # ответить надо на все вопросы
    res = await client.post(url, json={"answers": {q1: 0}}, headers=hst)
    assert res.status_code == 422
