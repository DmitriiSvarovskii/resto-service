import pytest
from pydantic import SecretStr

from app.core.config import Settings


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


def test_reject_same_database(settings: Settings) -> None:
    settings.database_url = SecretStr("postgresql://another@localhost/resto_service_test_db")
    with pytest.raises(ValueError):
        settings.connection_url()
