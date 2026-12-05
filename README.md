# Donish Academy — бэкенд

Python 3.12 · FastAPI · PostgreSQL · Redis · MinIO (S3) · Docker

## Первый запуск

```bash
# 1. Сервисы: база, Redis, хранилище файлов
docker compose up -d

# 2. Виртуальное окружение и библиотеки
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 3. Настройки
cp .env.example .env

# 4. Таблицы в базе и демо-пользователи (пароль у всех: password1)
alembic upgrade head
python -m app.scripts.seed_dev

# 5. Сервер
uvicorn app.main:app --reload
```

- Документация API: http://localhost:8000/docs
- Проверка: http://localhost:8000/health → `{"status": "ok"}`
- Консоль MinIO: http://localhost:9001

## Каждый день

```bash
docker compose up -d
source .venv/bin/activate
uvicorn app.main:app --reload
```

## Полезное

```bash
pytest                                   # тесты (нужен docker compose up -d)
ruff check . && ruff format .            # проверка и форматирование кода
alembic revision --autogenerate -m "..." # новая миграция после изменения models.py
docker compose down                      # остановить сервисы (данные остаются)
```

## Структура

```
app/
  main.py          — точка входа, CORS, подключение модулей
  models.py        — все таблицы (для Alembic)
  core/            — настройки, база, Redis, /health
  modules/         — модули: router, schemas, service, repository, models
alembic/           — миграции базы
tests/             — тесты
```
