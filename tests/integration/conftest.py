import pytest

from app.core.config import Settings


@pytest.fixture
def settings() -> Settings:
    config = Settings(app_env="test")
    config.connection_url()
    return config
