"""Демо-курсы для seed_dev — как в mocks/db.ts фронтенда.

Курс «Fullstack + AI»: 3 модуля (месяца), 36 уроков по 120 минут.
Плюс 6 курсов «скоро» без уроков (выключены).
"""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.learning.models import CourseModule, Lesson, Track

MODULES = [
    ("Месяц 1 · Frontend", "HTML, CSS, JavaScript и Git — делаем сайты", [
        "Мир IT и программирование", "HTML: каркас страницы", "HTML: ссылки, изображения и медиа",
        "HTML: формы", "CSS: подключение и базовые стили", "CSS: блочная модель", "CSS: Flexbox",
        "CSS: Grid и адаптивность", "CSS: визуальная полировка", "JavaScript: основы языка",
        "JavaScript: условия и функции", "JavaScript: массивы и объекты. AI как помощник",
        "JavaScript: DOM", "JavaScript: события и формы", "JavaScript: мини-проект",
        "Git и GitHub: основы",
    ]),
    ("Месяц 2 · React и Backend", "React, Node.js, Express, база данных и API", [
        "React: зачем нужен компонентный подход", "React: props и композиция",
        "React: state и события", "React: эффекты и работа с API", "React: маршрутизация",
        "Node.js: серверная среда", "Express: первый API", "REST API и CRUD",
        "Базы данных: основы", "Подключение базы данных", "Связка React + Express",
        "Авторизация: концепция", "Внешние API и AI API", "Подготовка к проекту",
    ]),
    ("Месяц 3 · Свой проект", "Собственный проект с AI-функцией — от идеи до защиты", [
        "Проект: архитектура и старт", "Проект: интерфейс", "Проект: backend и данные",
        "Проект: интеграции и AI-функция", "Проект: тестирование и подготовка защиты",
        "Защита проекта",
    ]),
]

COMING = [
    ("Backend Developer", "API, базы данных и серверная логика", ["C#", "ASP.NET Core", "SQL"]),
    ("React Developer", "Современные интерфейсы на React", ["TypeScript", "React", "Zustand"]),
    ("React Native Developer", "Мобильные приложения для iOS и Android", ["React Native", "Expo"]),
    ("UI/UX Designer", "Исследования, прототипы и дизайн интерфейсов", ["Figma", "UX"]),
    ("QA Engineer", "Ручное и автоматизированное тестирование", ["Тест-дизайн", "Playwright"]),
    ("Data Analyst", "Данные, SQL и визуализация", ["SQL", "Python", "pandas"]),
]

EXAMPLE = {
    "html": '<div class="card">\n  <h1>Привет, Donish!</h1>\n  <p>Моя первая страница</p>\n'
    '  <button class="btn">Начать</button>\n</div>',
    "css": ".card {\n  padding: 32px;\n  border-radius: 16px;\n  background: white;\n}\n"
    ".btn {\n  background: #1f9d4c;\n  color: white;\n  border: 0;\n  padding: 10px 18px;\n}",
    "js": "document.querySelector('.btn').addEventListener('click', () => {\n  alert('Поехали!');\n});",
}
VIDEOS = [
    "https://www.youtube.com/watch?v=UB1O30fR-EE",
    "https://www.youtube.com/watch?v=yfoY53QXEnI",
    "https://www.youtube.com/watch?v=W6NZfCO5SIk",
]


def theory(title: str, module: str) -> str:
    return (
        f"## {title}\n\nВ этом уроке разберём тему «{title}» модуля {module}. "
        "Сначала короткая теория, потом пример и практическое задание.\n\n"
        "### Главное\n\n- Пиши код маленькими шагами и сразу смотри результат.\n"
        "- Если что-то не работает — проверь, закрыты ли все теги и скобки."
    )


def quiz(n: int) -> list[dict]:
    base = [
        ("Какой тег делает самый главный заголовок?", ["<h1>", "<p>", "<title>"], 0),
        ("Где пишут стили сайта?", ["В HTML", "В CSS", "В JSON"], 1),
        ("Что делает JavaScript?", ["Структуру", "Внешний вид", "Поведение страницы"], 2),
        ("Как сохранить изменения в Git?", ["git commit", "git delete", "git open"], 0),
        ("Что такое API?", ["Язык стилей", "Способ общения программ", "Редактор кода"], 1),
    ]
    return [
        {"id": f"q{i + 1}", "type": "single_choice", "question": q, "options": o, "correct_answer_index": a}
        for i, (q, o, a) in enumerate(base[:n])
    ]


async def seed_learning(db: AsyncSession, branch_id: uuid.UUID) -> int:
    """Курсы филиала (Душанбе), которых ещё нет. Возвращает, сколько курсов создано."""
    created = 0
    mine = (Track.branch_id == branch_id,)
    exists = (
        await db.execute(select(Track).where(Track.title == "Fullstack + AI", *mine))
    ).scalar_one_or_none()
    if exists is None:
        track = Track(
            branch_id=branch_id,
            title="Fullstack + AI",
            description="3 месяца онлайн с ментором: frontend, backend и собственный проект с AI",
            icon="fullstack",
            is_active=True,
            stack=["HTML", "CSS", "JavaScript", "Git", "React", "Node.js", "Express", "SQL", "AI API"],
        )
        db.add(track)
        await db.flush()
        for mi, (title, description, lessons) in enumerate(MODULES, start=1):
            module = CourseModule(track_id=track.id, title=title, description=description, position=mi)
            db.add(module)
            await db.flush()
            for li, lesson_title in enumerate(lessons, start=1):
                db.add(
                    Lesson(
                        module_id=module.id,
                        title=lesson_title,
                        position=li,
                        duration_minutes=120,
                        xp_reward=50,
                        theory_content=theory(lesson_title, title),
                        video_url=VIDEOS[(mi + li) % len(VIDEOS)] if li <= 2 else "",
                        example_code=EXAMPLE,
                        exercise={
                            "type": "code",
                            "title": "Кнопка с hover-эффектом",
                            "description": "Создай кнопку «Записаться», которая при наведении меняет цвет фона.",
                            "criteria": [
                                "Есть элемент <button> с текстом «Записаться»",
                                "При наведении меняется цвет фона",
                                "Используется transition для плавности",
                            ],
                            "starter_code": {"html": "<button>Записаться</button>", "css": "", "js": ""},
                            "solution_code": None,
                        },
                        quiz=quiz(3 + li % 3),
                    )
                )
        created += 1

    for title, description, stack in COMING:
        if (await db.execute(select(Track.id).where(Track.title == title, *mine))).first():
            continue
        db.add(Track(branch_id=branch_id, title=title, description=description, icon="soon", is_active=False, stack=stack))
        created += 1
    await db.flush()
    return created
