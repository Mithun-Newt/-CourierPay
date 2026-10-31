import os
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_env: str = "development"
    api_v1_prefix: str = "/api/v1"
    log_level: str = "INFO"

    # Primary DB URL (defaults to PostgreSQL on 5433 per specification)
    database_url: str = os.getenv(
        "DATABASE_URL",
        "postgresql+psycopg://postgres:postgres@127.0.0.1:5433/courierpay_dev"
    )

    # Fallback/test DB URL if PostgreSQL is unavailable
    test_database_url: str = os.getenv(
        "TEST_DATABASE_URL",
        "sqlite:///./test_courierpay.db"
    )

    db_pool_size: int = 5
    db_max_overflow: int = 10
    db_echo: bool = False

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )


settings = Settings()
