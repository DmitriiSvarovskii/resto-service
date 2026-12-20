import hmac
import secrets
from datetime import UTC, datetime
from uuid import UUID

from fastapi import Request, Response
from fastapi.middleware.cors import CORSMiddleware
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.config import Settings
from app.core.errors import AppError
from app.modules.admin_auth.security import Identity, decode, invalid, signing_key
from app.modules.admin_auth.service import Grant

BASE = "/api/v1/admin"
AUTH = BASE + "/auth"


class AdminCors:
    """Do not share the Mini App origin list with credentialed requests."""

    def __init__(self, app: ASGIApp, config: Settings) -> None:
        methods = ["GET", "POST", "PATCH", "PUT", "DELETE"]
        self.admin = CORSMiddleware(
            app,
            allow_origins=config.admin_allowed_origins,
            allow_credentials=True,
            allow_methods=methods,
            allow_headers=["Content-Type", "X-CSRF-Token"],
            expose_headers=["Retry-After"],
        )
        self.client = CORSMiddleware(
            app,
            allow_origins=config.cors_origins,
            allow_methods=methods,
            allow_headers=["Authorization", "Content-Type", "Idempotency-Key"],
        )

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        path = scope.get("path", "")
        admin = path == BASE or path.startswith(BASE + "/")
        if admin and scope["type"] == "http":

            async def no_store(message: Message) -> None:
                if message["type"] == "http.response.start":
                    message.setdefault("headers", []).append((b"cache-control", b"no-store"))
                await send(message)

            await self.admin(scope, receive, no_store)
        else:
            await self.client(scope, receive, send)


def name(config: Settings, kind: str) -> str:
    if config.admin_cookie_secure:
        prefix = "__Host-" if kind == "csrf" else "__Secure-"
        return f"{prefix}resto_admin_{kind}"
    return f"resto_admin_{kind}_dev"


def read(request: Request, config: Settings, kind: str) -> str:
    key = name(config, kind)
    entries = [
        item.partition("=")[2].strip()
        for header in request.headers.getlist("cookie")
        for item in header.split(";")
        if item.partition("=")[0].strip() == key
    ]
    if len(entries) > 1:
        raise invalid()
    return entries[0] if entries else ""


def access(request: Request, config: Settings) -> Identity:
    raw = read(request, config, "access")
    if not raw:
        raise AppError(401, "ADMIN_AUTH_REQUIRED", "Требуется вход администратора")
    return decode(raw, config)


def csrf_value(config: Settings, sid: UUID | None, nonce: str) -> str:
    message = f"csrf:{sid}:{nonce}".encode()
    return nonce + "." + hmac.digest(signing_key(config), message, "sha256").hex()


def check_origin(request: Request, config: Settings) -> None:
    origins = request.headers.getlist("origin")
    if len(origins) != 1 or origins[0] not in config.admin_allowed_origins:
        raise AppError(403, "CSRF_FAILED", "Недопустимый источник")


def check_csrf(request: Request, config: Settings, sid: UUID | None) -> None:
    check_origin(request, config)
    values = request.headers.getlist("x-csrf-token")
    cookie = read(request, config, "csrf")
    if (
        len(values) != 1
        or not cookie.isascii()
        or not values[0].isascii()
        or len(cookie) != 108
        or not hmac.compare_digest(cookie, values[0])
        or not hmac.compare_digest(cookie, csrf_value(config, sid, cookie[:43]))
    ):
        raise AppError(403, "CSRF_FAILED", "Проверка CSRF не пройдена")


def set_csrf(response: Response, config: Settings, sid: UUID | None) -> None:
    response.set_cookie(
        name(config, "csrf"),
        csrf_value(config, sid, secrets.token_urlsafe(32)),
        path="/",
        secure=config.admin_cookie_secure,
        httponly=False,
        samesite="strict",
    )


def apply(response: Response, config: Settings, grant: Grant) -> None:
    now = datetime.now(UTC)
    for kind, token, path, expiry in (
        ("access", grant.access, BASE, grant.view.access_expires_at),
        ("refresh", grant.refresh, AUTH, grant.view.session_expires_at),
    ):
        response.set_cookie(
            name(config, kind),
            token,
            path=path,
            max_age=max(1, int((expiry - now).total_seconds())),
            expires=expiry,
            secure=config.admin_cookie_secure,
            httponly=True,
            samesite="strict",
        )
    set_csrf(response, config, grant.sid)


def clear(response: Response, config: Settings) -> None:
    for kind, path in (("access", BASE), ("refresh", AUTH)):
        response.delete_cookie(
            name(config, kind),
            path=path,
            secure=config.admin_cookie_secure,
            httponly=True,
            samesite="strict",
        )
    set_csrf(response, config, None)
