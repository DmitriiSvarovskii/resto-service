import asyncio
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import load_only, selectinload

from app.modules.admin.broadcast_models import BroadcastDelivery
from app.modules.admin.broadcasts import guests
from app.modules.admin.notifications import load
from app.modules.orders.models import Order, OrderItem, TelegramDelivery
from app.modules.orders.outbox import recipients
from app.modules.orders.transitions import now_utc
from app.modules.restaurants.models import NotificationSettings, Restaurant
from app.telegram.cards import card

LIMIT = 6
Sessions = async_sessionmaker[AsyncSession]
logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class Audience:
    revision: int
    orders: set[int]
    groups: dict[str, str]
    menu_url: str | None = None

    @classmethod
    def from_settings(cls, row: NotificationSettings) -> "Audience":
        return cls(row.revision, recipients(row), guests(row), row.menu_url)


class BotSettings:
    """One live configuration per bot. Never used to authorize incoming actions."""

    def __init__(self, row: NotificationSettings, ciphertext: bytes) -> None:
        self.restaurant_id = row.restaurant_id
        self.ciphertext = ciphertext
        self.audience = Audience.from_settings(row)

    async def resolve(self, session: AsyncSession, revision: int | None) -> Audience | None:
        if revision is None:
            return None
        if revision == self.audience.revision:
            return self.audience
        row = await load(session, self.restaurant_id)
        if not row.enabled or row.token_ciphertext != self.ciphertext:
            return None
        updated = Audience.from_settings(row)
        if updated.revision >= self.audience.revision:
            self.audience = updated
        return updated


async def due_job[Delivery: (TelegramDelivery, BroadcastDelivery)](
    session: AsyncSession, model: type[Delivery], now: datetime, settings: BotSettings
) -> tuple[Delivery, Audience] | None:
    # The scalar subquery is needed only for a candidate. Lock only the outbox row.
    revision = (
        select(NotificationSettings.revision)
        .where(
            NotificationSettings.restaurant_id == model.restaurant_id, NotificationSettings.enabled
        )
        .scalar_subquery()
    )
    result = (
        await session.execute(
            select(model, revision)
            .where(model.due <= now, model.restaurant_id == settings.restaurant_id)
            .order_by(model.due)
            .limit(1)
            .with_for_update(of=model, skip_locked=True)
        )
    ).first()
    if result is None:
        return None
    job, version = result
    audience = await settings.resolve(session, version)
    return (job, audience) if audience is not None else None


def lease(job: TelegramDelivery | BroadcastDelivery, now: datetime) -> None:
    job.attempts += 1
    job.due = now + timedelta(seconds=45)
    job.failure = "in_flight"


def retry_delay(attempt: int) -> int:
    return 5 * 2 ** (attempt - 1)


async def dispatch(db: Sessions, bot: Bot, settings: BotSettings) -> bool:
    async with db.begin() as session:
        now = now_utc()
        selected = await due_job(session, TelegramDelivery, now, settings)
        if not selected:
            return False
        job, audience = selected
        if job.chat_id not in audience.orders or job.bot_id not in (None, bot.id):
            job.due, job.failure = None, "recipient_changed"
            return True
        if job.attempts >= LIMIT:
            job.due, job.failure = None, "lease_expired"
            return True
        # The row belongs to this restaurant's outbox. Read live status and immutable
        # line snapshots without a separate customer lookup or a cartesian order join.
        details = (
            await session.execute(
                select(Order, Restaurant)
                .join(Restaurant, Restaurant.id == Order.restaurant_id)
                .where(Order.id == job.order_id, Order.restaurant_id == job.restaurant_id)
                .options(
                    load_only(Restaurant.timezone, Restaurant.default_language_code),
                    selectinload(Order.items).joinedload(OrderItem.modifiers),
                )
            )
        ).first()
        if details is None:
            job.due, job.failure = None, "missing_order"
            return True
        order, restaurant = details
        job.bot_id = bot.id
        lease(job, now)
        key, generation, attempt = job.id, job.generation, job.attempts
        chat, message = job.chat_id, job.message_id
        try:
            text, keyboard = card(restaurant, order, job, audience.menu_url)
        except (ValueError, KeyError, OverflowError):
            job.due, job.failure = None, "invalid_card"
            logger.error("Cannot render Telegram card")
            return True

    failure = None
    delay = retry_delay(attempt)
    permanent = False
    try:
        async with asyncio.timeout(15):
            if message is None:
                sent = await bot.send_message(
                    chat,
                    text,
                    reply_markup=keyboard,
                    disable_web_page_preview=True,
                    protect_content=True,
                )
                message = sent.message_id
            else:
                await bot.edit_message_text(
                    text,
                    chat_id=chat,
                    message_id=message,
                    reply_markup=keyboard,
                    disable_web_page_preview=True,
                )
    except TelegramRetryAfter as exc:
        delay = max(delay, exc.retry_after)
        failure = "rate_limit"
    except TelegramBadRequest as exc:
        if message is None or "message is not modified" not in exc.message.lower():
            permanent, failure = True, "bad_request"
    except TelegramForbiddenError:
        permanent, failure = True, "forbidden"
    except Exception:
        # A timeout does not prove that Telegram rejected sendMessage.
        failure = "unconfirmed"

    async with db.begin() as session:
        current = await session.get(TelegramDelivery, key, with_for_update=True)
        if current is None:
            return True
        if message is not None:
            current.message_id = message
        if current.generation == generation and current.attempts == attempt:
            current.failure = failure
            retry = failure and not permanent and attempt < LIMIT
            current.due = now_utc() + timedelta(seconds=delay) if retry else None
        if failure:
            logger.warning("Telegram delivery attempt failed: %s", failure)
    return True


async def deliver(db: Sessions, bot: Bot, settings: BotSettings, stop: asyncio.Event) -> None:
    while not stop.is_set():
        try:
            worked = await dispatch(db, bot, settings)
        except Exception:
            logger.error("Outbox unavailable")
            worked = False
        await asyncio.sleep(0.08 if worked else 1)
