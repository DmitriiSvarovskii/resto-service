"""One Telegram Mini App launch grants access to one order only."""

import re
import time
from dataclasses import dataclass
from uuid import UUID

import jwt
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError
from app.core.validation import SafeText
from app.modules.admin import notifications
from app.modules.admin import repository as admin
from app.modules.admin.schemas import AdminOrder
from app.modules.auth.service import AccessToken, verify_launch
from app.modules.cart.repository import lock_restaurant
from app.modules.orders import lifecycle, repository
from app.modules.orders.models import Order, Status
from app.modules.orders.schemas import HistoryEntry
from app.modules.restaurants.models import Restaurant

PURPOSE = "telegram_staff_order"


class Change(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_status: Status
    status: Status
    reason: SafeText | None = Field(default=None, max_length=500)


class Event(HistoryEntry):
    actor_name: str | None


class Detail(BaseModel):
    order: AdminOrder
    timezone: str
    history: list[Event]


@dataclass(frozen=True)
class Scope:
    restaurant_id: UUID
    order_id: UUID
    telegram_id: int


def denied() -> AppError:
    return AppError(403, "STAFF_ORDER_DENIED", "Нет доступа к заказу")


async def manager(session: AsyncSession, restaurant: Restaurant, telegram_id: int) -> str:
    settings = await notifications.load(session, restaurant.id)
    if settings.enabled and settings.token_ciphertext and settings.menu_url:
        for actor in settings.administrators:
            if (
                actor["telegram_id"] == str(telegram_id)
                and actor["active"] is True
                and actor["manage_orders"] is True
            ):
                return str(actor["name"])
    raise denied()


async def login(session: AsyncSession, config: Settings, raw: str) -> AccessToken:
    user, start = verify_launch(raw, config)
    if not start or not re.fullmatch(r"staff_[0-9a-f]{32}", start):
        raise denied()
    oid = UUID(hex=start[6:])
    restaurant = await lock_restaurant(session)
    await manager(session, restaurant, user.telegram_id)
    if not await session.scalar(
        select(Order.id).where(Order.restaurant_id == restaurant.id, Order.id == oid)
    ):
        raise denied()
    now = int(time.time())
    token = jwt.encode(
        {
            "aud": PURPOSE,
            "purpose": PURPOSE,
            "sub": str(user.telegram_id),
            "restaurant": str(restaurant.id),
            "order": str(oid),
            "iat": now,
            "exp": now + min(60, config.jwt_access_token_expire_minutes) * 60,
        },
        config.jwt_secret_key.get_secret_value(),
        algorithm=config.jwt_algorithm,
    )
    return AccessToken(access_token=token)


def verify(token: str, config: Settings) -> Scope:
    try:
        claims = jwt.decode(
            token,
            config.jwt_secret_key.get_secret_value(),
            algorithms=[config.jwt_algorithm],
            audience=PURPOSE,
            options={"require": ["sub", "exp", "iat", "restaurant", "order", "purpose"]},
        )
        if claims["purpose"] != PURPOSE or "sid" in claims:
            raise ValueError
        return Scope(UUID(claims["restaurant"]), UUID(claims["order"]), int(claims["sub"]))
    except (jwt.InvalidTokenError, ValueError, TypeError, AttributeError, OverflowError):
        raise AppError(401, "INVALID_TOKEN", "Сеанс недействителен") from None


async def detail(session: AsyncSession, scope: Scope, change: Change | None = None) -> Detail:
    # Same lock order as Telegram callbacks. Settings writes require an exclusive restaurant lock.
    restaurant = await lock_restaurant(session)
    if restaurant.id != scope.restaurant_id:
        raise denied()
    name = await manager(session, restaurant, scope.telegram_id)
    if change:
        order = await repository.locked_order(session, restaurant.id, scope.order_id, None)
        if not order:
            raise denied()
        if order.status != change.expected_status:
            raise AppError(409, "ORDER_STATUS_CHANGED", "Статус заказа изменился")
        await lifecycle.apply_transition(
            session,
            order,
            change.status,
            admin=True,
            actor_id=None,
            comment=change.reason if change.status == Status.CANCELLED else None,
            telegram_id=scope.telegram_id,
            telegram_name=name,
        )
    snapshot = await admin.order(
        session, restaurant.id, scope.order_id, shared_lock=change is None
    )
    history = await admin.history(session, restaurant.id, scope.order_id)
    return Detail(
        order=AdminOrder.model_validate(snapshot),
        timezone=restaurant.timezone,
        history=[
            Event(
                previous_status=entry.previous_status,
                new_status=entry.new_status,
                created_at=entry.created_at,
                source=entry.source,
                actor_name=entry.actor_telegram_name or entry.actor_name,
                comment=entry.comment,
            )
            for entry in history.items
        ],
    )
