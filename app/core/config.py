import json
import os
import sys
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import ArgumentError


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore", hide_input_in_errors=True
    )

    media_root: Path = Path.home() / ".local" / "share" / "resto-service" / "media"

    @field_validator("media_root")
    @classmethod
    def external_media(cls, value: Path) -> Path:
        if not value.is_absolute() or value.resolve().is_relative_to(
            Path(__file__).resolve().parents[2]
        ):
            raise ValueError("MEDIA_ROOT must be an absolute directory outside the project")
        return value.resolve()

    app_name: str = "Resto Service"
    app_env: str = "development"
    telegram_token_encryption_key: SecretStr | None = None
    telegram_bot_token: SecretStr = Field(min_length=1)
    telegram_init_data_max_age_seconds: int = Field(default=300, gt=0)
    jwt_secret_key: SecretStr = Field(min_length=32)
    jwt_algorithm: Literal["HS256"] = "HS256"
    jwt_access_token_expire_minutes: int = Field(default=60, gt=0)
    admin_jwt_secret_key: SecretStr | None = None
    admin_rate_limit_key: SecretStr | None = None
    admin_access_ttl_minutes: int = Field(default=15, ge=1, le=1440)
    admin_session_ttl_days: int = Field(default=7, ge=1, le=365)
    admin_cookie_secure: bool = True
    admin_allowed_origins: Annotated[list[str], NoDecode] = []
    admin_login_window_seconds: int = Field(default=900, ge=1, le=86400)
    admin_login_pair_limit: int = Field(default=5, ge=1)
    admin_login_user_limit: int = Field(default=20, ge=1)
    admin_login_ip_limit: int = Field(default=50, ge=1)
    admin_hash_concurrency: int = Field(default=2, ge=1, le=16)
    db_lock_timeout_ms: int = Field(default=5000, ge=1, le=60000)
    debug: bool = False
    api_v1_prefix: Literal["/api/v1"] = "/api/v1"
    database_url: SecretStr
    test_database_url: SecretStr | None = None
    cors_origins: Annotated[list[str], NoDecode] = []
    log_level: str = "INFO"

    @field_validator("cors_origins", "admin_allowed_origins", mode="before")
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

    def validate_admin(self) -> None:
        secrets = (self.admin_jwt_secret_key, self.admin_rate_limit_key, self.jwt_secret_key)
        keys = {value.get_secret_value().encode() for value in secrets if value}
        if len(keys) != 3 or any(len(key) < 32 for key in keys):
            raise ValueError("Distinct signing and rate limit keys of at least 32 bytes required")
        if not self.admin_allowed_origins:
            raise ValueError("ADMIN_ALLOWED_ORIGINS required")
        production = self.app_env.lower() == "production"
        if production and not self.admin_cookie_secure:
            raise ValueError("Production cookies require HTTPS")
        for value in self.admin_allowed_origins:
            origin = urlsplit(value)
            local = origin.hostname in {"localhost", "127.0.0.1", "::1"}
            if (
                not origin.hostname
                or origin.username is not None
                or value != f"{origin.scheme}://{origin.netloc}"
                or "*" in value
                or not value.isascii()
                or origin.scheme not in {"https", "http"}
                or (origin.scheme == "http" and (self.admin_cookie_secure or not local))
                or (not self.admin_cookie_secure and not local)
            ):
                raise ValueError("Unsafe admin origin")

    @classmethod
    def for_write(cls) -> "Settings":
        mode = os.environ.get("APP_ENV")
        if not mode:
            raise ValueError("Set APP_ENV explicitly before database operations")
        return cls(app_env=mode)

    def connection_url(self) -> URL:
        if self.app_env.lower() not in {"development", "production", "test", "testing"}:
            raise ValueError("Unknown APP_ENV")
        testing = self.app_env.lower() in {"test", "testing"} or "pytest" in sys.modules
        main = parse_url(self.database_url)
        if main.database == "resto_service_test_db" or {"database", "dbname"} & main.query.keys():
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
