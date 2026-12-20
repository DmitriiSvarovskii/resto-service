import asyncio
import hashlib
import hmac
import secrets
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import cache
from uuid import UUID, uuid4

import jwt
from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError

from app.core.config import Settings
from app.core.errors import AppError

hasher = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=1, type=Type.ID)
ISSUER = "resto-admin"
AUDIENCE = "resto-admin-api"


@cache
def dummy_hash() -> str:
    return hasher.hash(secrets.token_urlsafe(32))


def matches(encoded: str, password: str) -> bool:
    try:
        return hasher.verify(encoded, password)
    except (InvalidHashError, VerificationError):
        return False


class PasswordPool:
    def __init__(self, limit: int) -> None:
        self.slots = asyncio.Semaphore(limit)

    async def run[T](self, operation: Callable[[], T]) -> T:
        if self.slots.locked():
            raise AppError(503, "AUTH_BUSY", "Повторите позже")
        await self.slots.acquire()
        task = asyncio.create_task(asyncio.to_thread(operation))
        task.add_done_callback(lambda _: self.slots.release())
        return await asyncio.shield(task)


def digest(value: str) -> bytes:
    return hashlib.sha256(value.encode()).digest()


def signing_key(config: Settings) -> bytes:
    if not config.admin_jwt_secret_key:
        raise RuntimeError("Missing admin key")
    return config.admin_jwt_secret_key.get_secret_value().encode()


@dataclass(frozen=True)
class Identity:
    uid: UUID
    sid: UUID
    expires: datetime


def issue(
    uid: UUID, sid: UUID, deadline: datetime, config: Settings, now: datetime
) -> tuple[str, Identity]:
    expires = min(deadline, now + timedelta(minutes=config.admin_access_ttl_minutes))
    claims = {
        "sub": str(uid),
        "sid": str(sid),
        "jti": str(uuid4()),
        "purpose": "admin_access",
        "iss": ISSUER,
        "aud": AUDIENCE,
        "iat": int(now.timestamp()),
        "exp": int(expires.timestamp()),
    }
    value = jwt.encode(claims, signing_key(config), algorithm="HS256", headers={"typ": "admin+jwt"})
    return value, Identity(uid, sid, expires.replace(microsecond=0))


def invalid() -> AppError:
    return AppError(401, "ADMIN_SESSION_INVALID", "Сессия недействительна")


def decode(value: str, config: Settings) -> Identity:
    try:
        data = jwt.decode_complete(
            value,
            signing_key(config),
            algorithms=["HS256"],
            issuer=ISSUER,
            audience=AUDIENCE,
            options={
                "require": ["sub", "sid", "jti", "purpose", "iss", "aud", "iat", "exp"],
                "strict_aud": True,
            },
        )
        claims = data["payload"]
        if data["header"]["typ"] != "admin+jwt" or claims["purpose"] != "admin_access":
            raise invalid()
        UUID(claims["jti"])
        return Identity(
            UUID(claims["sub"]), UUID(claims["sid"]), datetime.fromtimestamp(claims["exp"], UTC)
        )
    except jwt.ExpiredSignatureError:
        raise AppError(401, "ADMIN_ACCESS_EXPIRED", "Срок доступа истёк") from None
    except (jwt.InvalidTokenError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        raise invalid() from None


def bucket(config: Settings, scope: str, value: str) -> bytes:
    if not config.admin_rate_limit_key:
        raise RuntimeError("Missing limit key")
    key = config.admin_rate_limit_key.get_secret_value().encode()
    return hmac.digest(key, f"{scope}:{value}".encode(), "sha256")
