import pytest

from scripts.cart_swagger import allow_login


@pytest.mark.parametrize(
    ("environment", "mode", "database"),
    [
        ("production", "test", "resto_service_test_db"),
        ("test", "production", "resto_service_test_db"),
        ("test", "test", "resto_service_db"),
        ("development", "test", "resto_service_test_db"),
        ("test", "test", None),
    ],
)
def test_reject_unsafe_login(
    monkeypatch: pytest.MonkeyPatch, environment: str, mode: str, database: str | None
) -> None:
    monkeypatch.setenv("APP_ENV", environment)
    assert not allow_login(mode, database)


def test_require_explicit_test_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("APP_ENV", raising=False)
    assert not allow_login("test", "resto_service_test_db")
    monkeypatch.setenv("APP_ENV", "test")
    assert allow_login("test", "resto_service_test_db")
