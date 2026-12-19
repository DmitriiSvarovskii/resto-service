"""Start a loopback-only test server with per-process credentials."""

import hmac
import json
import secrets
import sys
import time
from urllib.parse import urlencode

import uvicorn
from pydantic import SecretStr

from app.core.config import Settings
from app.main import create_app


def main() -> None:
    if not sys.stdout.isatty():
        raise SystemExit("Use an interactive terminal")
    token = secrets.token_urlsafe(32)
    config = Settings(
        app_env="test",
        telegram_bot_token=SecretStr(token),
        jwt_secret_key=SecretStr(secrets.token_urlsafe(48)),
        jwt_access_token_expire_minutes=15,
        telegram_init_data_max_age_seconds=300,
        cors_origins=[],
        debug=False,
    )
    if config.connection_url().database != "resto_service_test_db":
        raise SystemExit("Test database required")

    data = {
        "auth_date": str(int(time.time())),
        "user": json.dumps({"id": 2**52 + secrets.randbits(50), "first_name": "Local"}),
    }
    check = "\n".join(f"{key}={value}" for key, value in sorted(data.items()))
    key = hmac.digest(b"WebAppData", token.encode(), "sha256")
    data["hash"] = hmac.digest(key, check.encode(), "sha256").hex()
    print("http://127.0.0.1:8001/docs — POST /api/v1/auth/telegram (5 min)")
    print(json.dumps({"initData": urlencode(data)}))
    uvicorn.run(create_app(config), host="127.0.0.1", port=8001, access_log=False)


if __name__ == "__main__":
    main()
