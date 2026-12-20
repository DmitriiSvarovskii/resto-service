from unittest.mock import AsyncMock

import pytest
from pydantic import SecretStr

from app.core.config import Settings
from app.db.session import verify_database


@pytest.mark.parametrize(
    "target",
    [
        None,
        "postgresql://other@localhost/resto_service_db",
        "postgresql://localhost/unknown",
        "postgresql://localhost/resto_service_test_db?database=resto_service_db",
        "sqlite:///resto_service_test_db",
    ],
)
def test_reject_unsafe_database(settings: Settings, target: str | None) -> None:
    settings.test_database_url = SecretStr(target) if target else None
    with pytest.raises(ValueError):
        settings.connection_url()


def test_pytest_overrides_development(settings: Settings) -> None:
    settings.app_env = "development"
    assert settings.connection_url().database == "resto_service_test_db"


@pytest.mark.parametrize("key", ["database", "dbname"])
def test_primary_cannot_redirect(settings: Settings, key: str) -> None:
    settings.database_url = SecretStr(f"postgresql://localhost/main?{key}=resto_service_test_db")
    with pytest.raises(ValueError):
        settings.connection_url()


def test_write_requires_shell_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("APP_ENV", raising=False)
    with pytest.raises(ValueError, match="APP_ENV"):
        Settings.for_write()


@pytest.mark.parametrize("mode", ["", "tset", "test ", "staging"])
def test_unknown_mode_is_unsafe(settings: Settings, mode: str) -> None:
    settings.app_env = mode
    with pytest.raises(ValueError, match="APP_ENV"):
        settings.connection_url()


def test_reject_same_database(settings: Settings) -> None:
    settings.database_url = SecretStr("postgresql://another@localhost/resto_service_test_db")
    with pytest.raises(ValueError):
        settings.connection_url()


async def test_actual_target_must_match_test_url() -> None:
    connection = AsyncMock()
    connection.fetchval.return_value = "resto_service_db"
    with pytest.raises(RuntimeError, match="Unexpected PostgreSQL"):
        await verify_database(connection, "resto_service_test_db")
    connection.fetchval.assert_awaited_once_with("SELECT current_database()")
