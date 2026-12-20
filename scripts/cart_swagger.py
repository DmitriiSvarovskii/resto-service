"""Start a loopback-only test server with per-process credentials."""

import argparse
import asyncio
import hmac
import json
import os
import secrets
import sys
import time
from urllib.parse import urlencode
from uuid import UUID, uuid4

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import SecretStr
from sqlalchemy import text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.db.session import build_engine
from app.main import create_app
from app.modules.users.models import Role, User


async def test_role(config: Settings, uid: UUID, telegram_id: int, *, create: bool) -> None:
    engine = build_engine(config)
    try:
        async with AsyncSession(engine) as session, session.begin():
            if await session.scalar(text("SELECT current_database()")) != "resto_service_test_db":
                raise SystemExit("Test database required")
            if create:
                session.add(
                    User(id=uid, telegram_id=telegram_id, first_name="LocalAdmin", role=Role.ADMIN)
                )
            else:
                await session.execute(
                    update(User)
                    .where(User.id == uid, User.telegram_id == telegram_id)
                    .values(role=Role.CUSTOMER)
                )
    finally:
        await engine.dispose()


def signed_data(token: str, telegram_id: int, name: str) -> str:
    data = {
        "auth_date": str(int(time.time())),
        "user": json.dumps({"id": telegram_id, "first_name": name}),
    }
    check = "\n".join(f"{key}={value}" for key, value in sorted(data.items()))
    key = hmac.digest(b"WebAppData", token.encode(), "sha256")
    data["hash"] = hmac.digest(key, check.encode(), "sha256").hex()
    return urlencode(data)


def show_login(token: str, telegram_id: int, name: str) -> None:
    print(name)
    print(json.dumps({"initData": signed_data(token, telegram_id, name)}))


def allow_login(mode: str, database: str | None) -> bool:
    return (
        os.environ.get("APP_ENV") == "test"
        and mode == "test"
        and database == "resto_service_test_db"
    )


def enable_local_login(app: FastAPI, config: Settings, token: str) -> None:
    if not allow_login(config.app_env, config.connection_url().database):
        raise SystemExit("Explicit APP_ENV=test and test database required")

    @app.post("/_local/login", include_in_schema=False)
    async def local_login(request: Request) -> JSONResponse:
        if (
            not request.client
            or request.client.host != "127.0.0.1"
            or request.headers.get("host") != "127.0.0.1:8001"
            or "origin" in request.headers
            or request.headers.get("x-local-client") != "vite"
        ):
            raise HTTPException(404)
        async with app.state.sessions() as session:
            database = await session.scalar(text("SELECT current_database()"))
        if not allow_login(config.app_env, database):
            raise HTTPException(403)
        return JSONResponse(
            {"initData": signed_data(token, 2**52 - 123, "LocalClient")},
            headers={"Cache-Control": "no-store"},
        )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--admin", action="store_true", help="Test rejection of a Telegram ADMIN")
    parser.add_argument("--client", action="store_true", help="Enable local Vite test login")
    args = parser.parse_args()
    if args.client and os.environ.get("APP_ENV") != "test":
        raise SystemExit("Explicit APP_ENV=test required")
    if not sys.stdout.isatty():
        raise SystemExit("Use an interactive terminal")
    token = secrets.token_urlsafe(32)
    config = Settings(
        app_env="test",
        telegram_bot_token=SecretStr(token),
        jwt_secret_key=SecretStr(secrets.token_urlsafe(48)),
        admin_jwt_secret_key=SecretStr(secrets.token_urlsafe(48)),
        admin_rate_limit_key=SecretStr(secrets.token_urlsafe(48)),
        admin_allowed_origins=["http://localhost:5173", "http://127.0.0.1:8001"],
        admin_cookie_secure=False,
        jwt_access_token_expire_minutes=30 if args.admin else 15,
        telegram_init_data_max_age_seconds=300,
        cors_origins=[],
        debug=False,
    )
    if config.connection_url().database != "resto_service_test_db":
        raise SystemExit("Test database required")

    uid = uuid4()
    admin_id = 2**52 + 2**50 + secrets.randbits(50)
    if args.admin:
        asyncio.run(test_role(config, uid, admin_id, create=True))
    try:
        print("http://127.0.0.1:8001/docs — POST /api/v1/auth/telegram (5 min)")
        show_login(token, 2**52 + secrets.randbits(50), "Local")
        if args.admin:
            show_login(token, admin_id, "LocalAdmin")
        app = create_app(config)
        if args.client:
            enable_local_login(app, config, token)
        uvicorn.run(app, host="127.0.0.1", port=8001, access_log=False, proxy_headers=False)
    finally:
        if args.admin:
            asyncio.run(test_role(config, uid, admin_id, create=False))


if __name__ == "__main__":
    main()
