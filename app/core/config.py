"""Настройки приложения. Значения берутся из переменных окружения и файла .env."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "dev"  # dev | test | staging | production
    app_name: str = "Donish Academy API"

    postgres_user: str = "donish"
    postgres_password: str = "donish_dev_password"
    postgres_db: str = "donish"
    postgres_host: str = "localhost"
    postgres_port: int = 5432

    redis_url: str = "redis://localhost:6379/0"

    s3_endpoint: str = "http://localhost:9000"
    s3_access_key: str = "donish"
    s3_secret_key: str = "donish_dev_password"
    s3_bucket: str = "donish"
    # пока нет S3 (этап 7) — файлы лежат в этой папке на диске
    storage_dir: str = "storage"

    # строка «адрес1,адрес2» → список
    cors_origins: str = "http://localhost:5173"
    # адрес фронтенда — для ссылки «восстановить пароль»
    frontend_url: str = "http://localhost:5173"

    # --- Вход и токены ---
    # секрет для подписи JWT; на сервере — длинная случайная строка, только в .env
    jwt_secret: str = "dev-secret-change-me-in-production-0123456789"
    access_token_minutes: int = 15
    refresh_token_days: int = 30
    # cookie с refresh-токеном: Secure — только по HTTPS (на сервере True)
    cookie_secure: bool = False

    # AI-ментор: сколько вопросов в день может задать ученик
    ai_daily_limit: int = 20
    # напоминания «урок через 30 минут» и «оплата заканчивается» (раз в минуту)
    reminders_enabled: bool = True
    cookie_domain: str | None = None
    # логин сотрудника «azim» = почта «azim@donish.tj»
    staff_email_domain: str = "donish.tj"
    # защита от подбора пароля
    login_max_attempts: int = 5
    login_block_minutes: int = 15

    @property
    def database_url(self) -> str:
        """Адрес базы для SQLAlchemy (асинхронный драйвер asyncpg)."""
        return (
            f"postgresql+asyncpg://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
