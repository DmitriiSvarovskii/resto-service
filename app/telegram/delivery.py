import asyncio
import logging
from datetime import datetime, timedelta
from typing import TypeVar

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.modules.admin.broadcast_models import BroadcastDelivery
from app.modules.admin.notifications import load
from app.modules.orders import repository
from app.modules.orders.models import Order, TelegramDelivery
from app.modules.orders.outbox import recipients
from app.modules.orders.transitions import now_utc
from app.modules.restaurants.models import Restaurant
from app.telegram.cards import card

LIMIT = 6
Sessions = async_sessionmaker[AsyncSession]
logger = logging.getLogger(__name__)


Delivery = TypeVar("Delivery", TelegramDelivery, BroadcastDelivery)


async def due_job(session: AsyncSession, model: type[Delivery], now: datetime) -> Delivery | None:
    return await session.scalar(
        select(model).where(model.due <= now).order_by(model.due)
        .limit(1).with_for_update(skip_locked=True)
    )


def lease(job: TelegramDelivery | BroadcastDelivery, now: datetime) -> None:
    job.attempts += 1
    job.due = now + timedelta(seconds=45)
    job.failure = "in_flight"


def retry_delay(attempt: int) -> int:
    return 5 * 2 ** (attempt - 1)


async def dispatch(db: Sessions, bot: Bot, ciphertext: bytes) -> bool:
    async with db.begin() as session:
        now = now_utc()
        job = await due_job(session, TelegramDelivery, now)
        if not job:
            return False
        settings = await load(session, job.restaurant_id)
        if not settings.enabled or settings.token_ciphertext != ciphertext:
            return False
        if job.chat_id not in recipients(settings) or job.bot_id not in (None, bot.id):
            job.due, job.failure = None, "recipient_changed"
            return True
        if job.attempts >= LIMIT:
            job.due, job.failure = None, "lease_expired"
            return True
        restaurant = await session.get(Restaurant, job.restaurant_id)
        owner = await session.scalar(select(Order.user_id).where(
            Order.id == job.order_id, Order.restaurant_id == job.restaurant_id))
        if restaurant is None or owner is None:
            job.due, job.failure = None, "missing_order"
            return True
        order = await repository.find(session, restaurant.id, owner, order_id=job.order_id)
        assert order is not None
        job.bot_id = bot.id
        lease(job, now)
        key, generation, attempt = job.id, job.generation, job.attempts
        chat, message = job.chat_id, job.message_id
        try:
            text, keyboard = card(restaurant, order, job)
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
                sent = await bot.send_message(chat, text, reply_markup=keyboard,
                                              disable_web_page_preview=True, protect_content=True)
                message = sent.message_id
            else:
                await bot.edit_message_text(text, chat_id=chat, message_id=message,
                                            reply_markup=keyboard, disable_web_page_preview=True)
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


async def deliver(db: Sessions, bot: Bot, ciphertext: bytes, stop: asyncio.Event) -> None:
    while not stop.is_set():
        try:
            worked = await dispatch(db, bot, ciphertext)
        except Exception:
            logger.error("Outbox unavailable")
            worked = False
        await asyncio.sleep(0.08 if worked else 1)
