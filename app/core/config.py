"""Настройки приложения. Значения берутся из переменных окружения и файла .env."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "dev"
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

    # строка «адрес1,адрес2» → список
    cors_origins: str = "http://localhost:5173"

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
