import hashlib
import hmac
import re
import time
from urllib.parse import parse_qsl
from uuid import UUID

import jwt
from pydantic import BaseModel, ConfigDict, Field

from app.core.config import Settings
from app.core.errors import AppError
from app.modules.users.schemas import TelegramUser


class TelegramLogin(BaseModel):
    model_config = ConfigDict(extra="forbid")

    init_data: str = Field(alias="initData", min_length=1, max_length=16384)


class AccessToken(BaseModel):
    access_token: str
    token_type: str = "bearer"


def verify_telegram(raw: str, config: Settings) -> TelegramUser:
    return verify_launch(raw, config)[0]


def verify_launch(raw: str, config: Settings) -> tuple[TelegramUser, str | None]:
    """The client Mini App owner signs initData, even if another bot sent the link."""
    try:
        pairs = parse_qsl(
            raw, keep_blank_values=True, strict_parsing=True, errors="strict", max_num_fields=64
        )
        fields = dict(pairs)
        if len(fields) != len(pairs) or any(
            not re.fullmatch("[a-zA-Z0-9_]+", key) or "\n" in value for key, value in pairs
        ):
            raise ValueError
        signature = fields.pop("hash")
        check = "\n".join(f"{key}={fields[key]}" for key in sorted(fields))
        token = config.telegram_bot_token.get_secret_value().encode()
        key = hmac.digest(b"WebAppData", token, "sha256")
        expected = hmac.new(key, check.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, signature):
            raise ValueError
        date = fields["auth_date"]
        if not re.fullmatch("[0-9]{1,12}", date):
            raise ValueError
        age = int(time.time()) - int(date)
        if not 0 <= age <= config.telegram_init_data_max_age_seconds:
            raise ValueError
        return TelegramUser.model_validate_json(fields["user"]), fields.get("start_param")
    except (KeyError, ValueError, TypeError):
        raise AppError(401, "INVALID_TELEGRAM_AUTH", "Ошибка авторизации Telegram") from None


def issue_token(user_id: UUID, config: Settings) -> AccessToken:
    now = int(time.time())
    expires = now + config.jwt_access_token_expire_minutes * 60
    token = jwt.encode(
        {"sub": str(user_id), "iat": now, "exp": expires, "purpose": "telegram_access"},
        config.jwt_secret_key.get_secret_value(),
        algorithm=config.jwt_algorithm,
    )
    return AccessToken(access_token=token)


def verify_token(token: str, config: Settings) -> UUID:
    try:
        claims = jwt.decode(
            token,
            config.jwt_secret_key.get_secret_value(),
            algorithms=[config.jwt_algorithm],
            options={"require": ["sub", "exp", "iat"]},
        )
        # Old Telegram JWTs lacked purpose and use the same dedicated Telegram key.
        if claims.get("purpose", "telegram_access") != "telegram_access" or "sid" in claims:
            raise ValueError
        return UUID(claims["sub"])
    except (jwt.InvalidTokenError, ValueError, TypeError, AttributeError, OverflowError):
        raise AppError(401, "INVALID_TOKEN", "Недействительный токен") from None
