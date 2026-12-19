import pytest

from app.core.config import Settings


@pytest.fixture
def settings() -> Settings:
    config = Settings(
        app_env="test",
        telegram_bot_token="synthetic-bot",
        jwt_secret_key="x" * 64,
        jwt_algorithm="HS256",
        telegram_init_data_max_age_seconds=300,
        jwt_access_token_expire_minutes=60,
    )
    config.connection_url()
    return config
