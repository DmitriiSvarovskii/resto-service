import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import jwt
import pytest
from fastapi import Response
from httpx import AsyncClient

from app.core.config import Settings
from app.core.errors import AppError
from app.modules.admin_auth import cookies, security
from app.modules.admin_auth.schemas import normalize_login, validate_password
from app.modules.auth.service import issue_token, verify_token


def test_format() -> None:
    assert normalize_login(" Admin.Example ") == "admin.example"
    for login in ("", "ab", "a" * 65, "a b", "Админ", "a\x00b"):
        with pytest.raises(ValueError):
            normalize_login(login)
    for length in (14, 129):
        with pytest.raises(ValueError):
            validate_password("a" * length)
    assert validate_password(" " + "ю" * 14).startswith(" ")
    assert len(validate_password("a" * 128)) == 128


def test_hashes() -> None:
    value = uuid4().hex
    first = security.hasher.hash(value)
    second = security.hasher.hash(value)
    assert first.startswith("$argon2id$v=19$m=65536,t=3,p=1$")
    assert first != second
    assert security.matches(first, value)
    assert not security.matches(first, value + "x")


def test_token_domains(settings: Settings) -> None:
    uid, sid = uuid4(), uuid4()
    now = datetime.now(UTC).replace(microsecond=0)
    deadline = now + timedelta(seconds=30)
    raw, identity = security.issue(uid, sid, deadline, settings, now)
    assert security.decode(raw, settings) == identity
    assert identity.expires == deadline
    with pytest.raises(AppError):
        verify_token(raw, settings)
    with pytest.raises(AppError):
        security.decode(issue_token(uid, settings).access_token, settings)
    claims = jwt.decode(raw, options={"verify_signature": False})
    for key in ("purpose", "iss", "aud", "sid", "jti"):
        wrong = jwt.encode(
            claims | {key: "wrong"}, security.signing_key(settings), headers={"typ": "admin+jwt"}
        )
        with pytest.raises(AppError):
            security.decode(wrong, settings)
    expired, _ = security.issue(uid, sid, now, settings, now - timedelta(minutes=20))
    with pytest.raises(AppError) as error:
        security.decode(expired, settings)
    assert error.value.error.code == "ADMIN_ACCESS_EXPIRED"


def test_cookie_policy(settings: Settings) -> None:
    settings.app_env = "production"
    with pytest.raises(ValueError):
        settings.validate_admin()
    settings.admin_cookie_secure = True
    with pytest.raises(ValueError):
        settings.validate_admin()
    settings.admin_allowed_origins = ["https://panel.example.org"]
    settings.validate_admin()
    response = Response()
    cookies.set_csrf(response, settings, None)
    header = response.headers["set-cookie"]
    assert "__Host-" in header and "Secure" in header and "HttpOnly" not in header
    assert "SameSite=strict" in header and "Domain=" not in header
    settings.admin_jwt_secret_key = settings.jwt_secret_key
    with pytest.raises(ValueError):
        settings.validate_admin()


async def test_hash_capacity() -> None:
    pool = security.PasswordPool(1)
    async with pool.slots:
        with pytest.raises(AppError) as error:
            await pool.run(lambda: True)
        assert error.value.status == 503
    assert await asyncio.wait_for(pool.run(lambda: True), timeout=3)


async def test_admin_cors(client: AsyncClient) -> None:
    headers = {
        "Origin": "http://localhost:5173",
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "content-type,x-csrf-token",
    }
    path = "/api/v1/admin/auth/login"
    result = await client.options(path, headers=headers)
    assert result.status_code == 200
    assert result.headers["access-control-allow-credentials"] == "true"
    headers["Origin"] = "https://other.invalid"
    denied = await client.options(path, headers=headers)
    assert "access-control-allow-origin" not in denied.headers


async def test_auth_schema(client: AsyncClient) -> None:
    paths = (await client.get("/openapi.json")).json()["paths"]
    assert paths["/api/v1/admin/settings"]["get"]["security"] == [{"admin_access": []}]
    assert paths["/api/v1/admin/auth/refresh"]["post"]["security"] == [{"admin_refresh": []}]
    assert paths["/api/v1/users/me"]["get"]["security"] == [{"HTTPBearer": []}]
    params = paths["/api/v1/admin/settings"]["patch"]["parameters"]
    assert any(p["name"] == "X-CSRF-Token" and p["required"] for p in params)
