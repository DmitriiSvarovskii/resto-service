import json
import sys
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import ArgumentError


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore", hide_input_in_errors=True
    )

    app_name: str = "Resto Service"
    app_env: str = "development"
    telegram_bot_token: SecretStr = Field(min_length=1)
    telegram_init_data_max_age_seconds: int = Field(default=300, gt=0)
    jwt_secret_key: SecretStr = Field(min_length=32)
    jwt_algorithm: Literal["HS256"] = "HS256"
    jwt_access_token_expire_minutes: int = Field(default=60, gt=0)
    debug: bool = False
    api_v1_prefix: Literal["/api/v1"] = "/api/v1"
    database_url: SecretStr
    test_database_url: SecretStr | None = None
    cors_origins: Annotated[list[str], NoDecode] = []
    log_level: str = "INFO"

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_origins(cls, value: str | list[str]) -> list[str]:
        if isinstance(value, str):
            value = value.strip()
            value = json.loads(value) if value.startswith("[") else value.split(",")
        if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
            raise ValueError("Expected a list of origins")
        origins = [item.strip().rstrip("/") for item in value if item.strip()]
        if "*" in origins:
            raise ValueError("Specify explicit CORS origins")
        return origins

    def connection_url(self) -> URL:
        testing = self.app_env.lower() in {"test", "testing"} or "pytest" in sys.modules
        main = parse_url(self.database_url)
        if main.database == "resto_service_test_db":
            raise ValueError("DATABASE_URL must identify the primary database")
        if not testing:
            return main
        if not self.test_database_url:
            raise ValueError("TEST_DATABASE_URL is required in test mode")
        test = parse_url(self.test_database_url)
        if test.database != "resto_service_test_db" or test.query:
            raise ValueError("Unsafe test database configuration")
        return test


def parse_url(secret: SecretStr) -> URL:
    try:
        url = make_url(secret.get_secret_value())
    except (ArgumentError, ValueError):
        raise ValueError("Invalid PostgreSQL connection URL") from None
    if url.drivername not in {"postgresql", "postgresql+asyncpg"} or not url.database:
        raise ValueError("Expected a PostgreSQL database URL")
    return url.set(drivername="postgresql+asyncpg")
