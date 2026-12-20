import hashlib
import hmac
import json
import time
from collections.abc import AsyncIterator, Callable
from urllib.parse import urlencode

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.main import create_app


@pytest.fixture
def settings() -> Settings:
    return Settings(
        telegram_bot_token="synthetic-bot",
        jwt_secret_key="x" * 64,
        admin_jwt_secret_key="a" * 64,
        admin_rate_limit_key="b" * 64,
        admin_cookie_secure=False,
        admin_allowed_origins=["http://localhost:5173"],
        admin_login_pair_limit=5,
        admin_login_ip_limit=50,
        admin_login_user_limit=20,
        admin_access_ttl_minutes=15,
        admin_session_ttl_days=7,
        jwt_algorithm="HS256",
        telegram_init_data_max_age_seconds=300,
        jwt_access_token_expire_minutes=60,
        _env_file=None,
        app_env="test",
        database_url="postgresql+asyncpg://localhost/resto_service_db",
        test_database_url="postgresql+asyncpg://localhost/resto_service_test_db",
        cors_origins=["http://localhost:5173"],
    )


@pytest.fixture
def application(settings: Settings) -> FastAPI:
    return create_app(settings)


@pytest.fixture
async def client(application: FastAPI) -> AsyncIterator[AsyncClient]:
    async with application.router.lifespan_context(application):
        transport = ASGITransport(app=application, raise_app_exceptions=False)
        async with AsyncClient(transport=transport, base_url="http://test") as http:
            yield http


@pytest.fixture
def signed(settings: Settings) -> Callable[..., str]:
    def sign(uid: int = 1, name: str = "Test", date: str | None = None) -> str:
        data = {
            "user": json.dumps({"id": uid, "first_name": name}),
            "auth_date": str(int(time.time())) if date is None else date,
            "query_id": "test+query",
        }
        check = "\n".join(f"{key}={value}" for key, value in sorted(data.items()))
        secret = settings.telegram_bot_token.get_secret_value().encode()
        key = hmac.new(b"WebAppData", secret, hashlib.sha256).digest()
        data["hash"] = hmac.digest(key, check.encode(), "sha256").hex()
        return urlencode(data)

    return sign
