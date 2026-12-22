"""One versioned notification configuration per restaurant."""

import asyncio
import logging
import re
from contextvars import ContextVar
from typing import Annotated, Literal, Self
from uuid import UUID

import httpx
from cryptography.fernet import Fernet, InvalidToken
from pydantic import BaseModel, ConfigDict, Field, SecretStr, StringConstraints, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import undefer

from app.core.config import Settings
from app.core.errors import AppError
from app.core.validation import SafeText
from app.modules.admin.broadcast_models import Broadcast
from app.modules.restaurants.models import DEFAULT_WELCOME, NotificationSettings

Name = Annotated[SafeText, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
# IDs travel as strings to preserve all digits in the browser.
UserId = Annotated[str, Field(pattern=r"^[1-9][0-9]{0,15}$")]
GroupId = Annotated[str, Field(pattern=r"^-[1-9][0-9]{0,15}$")]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)


class Administrator(Strict):
    name: Name
    telegram_id: UserId
    active: bool
    personal_notifications: bool
    manage_orders: bool


class Group(Strict):
    name: Name
    chat_id: GroupId
    kind: Literal["admin", "guest"]
    active: bool


class Configuration(Strict):
    revision: int = Field(ge=0)
    enabled: bool
    welcome_message: SafeText = Field(default=DEFAULT_WELCOME, min_length=1, max_length=4096)
    menu_url: str | None = Field(
        default=None,
        max_length=128,
        pattern=r"^https://t\.me/[A-Za-z][A-Za-z0-9_]{3,31}(?:/[A-Za-z0-9_]{1,64})?\?startapp$",
    )
    administrators: list[Administrator] = Field(max_length=100)
    groups: list[Group] = Field(max_length=100)


class View(Configuration):
    token_configured: bool


class Update(Configuration):
    token: SecretStr | None = Field(default=None, exclude=True, repr=False)

    @model_validator(mode="after")
    def unique_targets(self) -> Self:
        if not self.welcome_message.strip():
            raise ValueError("Empty welcome message")
        ids = [a.telegram_id for a in self.administrators] + [g.chat_id for g in self.groups]
        if len(set(ids)) != len(ids) or any(abs(int(i)) >= 2**52 for i in ids):
            raise ValueError("Invalid or duplicate Telegram ID")
        return self


class Probe(Strict):
    revision: int = Field(ge=0)
    token: SecretStr | None = Field(default=None, exclude=True, repr=False)


class TestMessage(Strict):
    revision: int = Field(ge=0)
    chat_id: UserId | GroupId
    language: Literal["ru", "en"]
    menu_button: bool = False


def menu_label(language: str) -> str:
    return "Открыть меню" if language == "ru" else "Open menu"


def cipher(config: Settings) -> Fernet:
    key = config.telegram_token_encryption_key
    if key:
        try:
            return Fernet(key.get_secret_value().encode("ascii"))
        except ValueError:
            pass
    raise AppError(409, "BOT_KEY", "Проверьте ключ шифрования уведомлений")


def checked(token: SecretStr) -> str:
    value = token.get_secret_value().strip()
    if len(value) > 256 or not re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]+", value):
        raise AppError(422, "BOT_TOKEN", "Проверьте токен бота")
    return value


async def load(
    session: AsyncSession, restaurant_id: UUID, revision: int | None = None
) -> NotificationSettings:
    row = await session.scalar(
        select(NotificationSettings)
        .options(undefer(NotificationSettings.token_ciphertext))
        .where(NotificationSettings.restaurant_id == restaurant_id)
    )
    if row is None:
        row = NotificationSettings(
            restaurant_id=restaurant_id, revision=0, enabled=False, administrators=[], groups=[],
            welcome_message=DEFAULT_WELCOME,
        )
    if revision is not None and revision != row.revision:
        raise AppError(409, "EDIT_CONFLICT", "Настройки изменены")
    return row


def view(row: NotificationSettings) -> View:
    return View.model_validate(
        {
            "revision": row.revision,
            "enabled": row.enabled,
            "welcome_message": row.welcome_message,
            "menu_url": row.menu_url,
            "token_configured": bool(row.token_ciphertext),
            "administrators": row.administrators,
            "groups": row.groups,
        }
    )


async def save(session: AsyncSession, restaurant_id: UUID, data: Update, config: Settings) -> View:
    row = await load(session, restaurant_id, data.revision)
    if data.token is not None:
        row.token_ciphertext = cipher(config).encrypt(checked(data.token).encode())
    if data.enabled and not row.token_ciphertext:
        raise AppError(422, "BOT_TOKEN", "Укажите токен бота")
    if "menu_url" in data.model_fields_set:
        if row.menu_url and not data.menu_url and await session.scalar(
            select(Broadcast.id)
            .where(Broadcast.restaurant_id == restaurant_id, Broadcast.menu_button)
            .limit(1)
        ):
            raise AppError(409, "BOT_MENU_IN_USE", "Ссылка используется в рассылках")
        row.menu_url = data.menu_url
    if "welcome_message" in data.model_fields_set:
        row.welcome_message = data.welcome_message
    row.enabled = data.enabled
    row.administrators = [a.model_dump() for a in data.administrators]
    row.groups = [g.model_dump() for g in data.groups]
    row.revision += 1
    session.add(row)
    result = view(row)
    await session.commit()
    return result


# HTTPX includes the bot token in the URL even at INFO level.
_private = ContextVar("private_telegram_request", default=False)


class TelegramFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        return not _private.get()


for _logger in (
    "httpx",
    "httpcore.connection",
    "httpcore.http11",
    "httpcore.http2",
    "httpcore.proxy",
    "httpcore.socks",
):
    logging.getLogger(_logger).addFilter(TelegramFilter())


def stored_token(row: NotificationSettings, config: Settings) -> str:
    if not row.token_ciphertext:
        raise AppError(422, "BOT_TOKEN", "Укажите токен бота")
    try:
        return checked(SecretStr(cipher(config).decrypt(row.token_ciphertext).decode()))
    except (InvalidToken, UnicodeError):
        raise AppError(409, "BOT_KEY", "Не удалось прочитать токен") from None


async def diagnostic(
    session: AsyncSession, restaurant_id: UUID, data: Probe | TestMessage, config: Settings
) -> None:
    row = await load(session, restaurant_id, data.revision)
    payload: dict[str, object] = {}
    method = "getMe"
    if isinstance(data, TestMessage):
        targets = view(row)
        allowed = {
            a.telegram_id for a in targets.administrators if a.active and a.personal_notifications
        }
        allowed.update(g.chat_id for g in targets.groups if g.active)
        if data.chat_id not in allowed:
            raise AppError(422, "BOT_TARGET", "Получатель недоступен")
        method = "sendMessage"
        payload = {
            "chat_id": int(data.chat_id),
            "text": "Resto Service · "
            + (
                "Отправка уведомлений работает"
                if data.language == "ru"
                else "Test notification delivered"
            ),
        }
        if data.menu_button:
            if not row.menu_url:
                raise AppError(422, "BOT_MENU_REQUIRED", "Укажите ссылку на меню")
            button = {"text": menu_label(data.language), "url": row.menu_url}
            payload["reply_markup"] = {"inline_keyboard": [[button]]}
    if isinstance(data, Probe) and data.token is not None:
        token = checked(data.token)
    else:
        token = stored_token(row, config)
    # Release restaurant and session locks before external I/O.
    await session.commit()
    scope = _private.set(True)
    try:
        async with (
            asyncio.timeout(12),
            httpx.AsyncClient(
                timeout=httpx.Timeout(8.0, connect=3.0), trust_env=False, follow_redirects=False
            ) as client,
        ):
            response = await client.post(
                f"https://api.telegram.org/bot{token}/{method}", json=payload
            )
            body = response.json()
    except (httpx.HTTPError, TimeoutError, ValueError):
        raise AppError(422, "BOT_NETWORK", "Не удалось подтвердить ответ Telegram") from None
    finally:
        _private.reset(scope)
    if isinstance(body, dict):
        result = body.get("result")
        if response.is_success and body.get("ok") is True and isinstance(result, dict):
            if method == "getMe" and result.get("is_bot") is True:
                return
            if method == "sendMessage" and type(result.get("message_id")) is int:
                return
        code = body.get("error_code")
        if code in (401, 404):
            raise AppError(422, "BOT_TOKEN", "Проверьте токен бота")
        if code == 429:
            raise AppError(429, "BOT_LIMIT", "Повторите позже")
        if code in (400, 403) and method == "sendMessage":
            raise AppError(422, "BOT_TARGET", "Проверьте доступ бота к чату")
    raise AppError(422, "BOT_NETWORK", "Не удалось подтвердить ответ Telegram")
