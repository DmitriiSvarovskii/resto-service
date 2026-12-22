import asyncio
import logging
import re
from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID

from aiogram import Bot
from aiogram.types import ForceReply, Message, ReplyParameters, Update
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.admin.notifications import load
from app.modules.cart.repository import lock_restaurant
from app.modules.orders import lifecycle, repository, transitions
from app.modules.orders.models import Fulfillment, Status, TelegramCursor, TelegramDelivery
from app.modules.orders.outbox import recipients
from app.modules.orders.transitions import now_utc
from app.telegram.cards import CODES
from app.telegram.delivery import Sessions

logger = logging.getLogger(__name__)
CALLBACK = re.compile(r"o:([0-9a-f]{32}):([A-Z]):(open|[A-Z]|[0-9]{1,6})")
REASONS = {Status.CANCELLED, Status.REJECTED}


@dataclass(frozen=True)
class Response:
    text: str
    prompt: tuple[UUID, int, int, int, Status, Status] | None = None


async def handle(
    session: AsyncSession, bot: Bot, update: Update, ciphertext: bytes
) -> Response | None:
    callback = update.callback_query
    message = callback.message if callback else update.message
    if not isinstance(message, Message):
        return None
    actor = callback.from_user if callback else message.from_user
    if not actor or actor.is_bot or (not callback and message.sender_chat):
        return None
    chat = message.chat.id
    reply = message.reply_to_message
    start = not callback and (message.text or "").split(maxsplit=1)[:1] == ["/start"]
    if (
        not callback
        and not start
        and not (reply and reply.from_user and reply.from_user.id == bot.id)
    ):
        return None
    restaurant = await lock_restaurant(session)
    settings = await load(session, restaurant.id)
    if not settings.enabled or settings.token_ciphertext != ciphertext:
        return None
    ru = restaurant.default_language_code == "ru"
    denied = Response("Нет доступа" if ru else "Access denied")
    stale = Response(
        "Заказ изменился. Откройте его заново." if ru else "Order changed. Open it again."
    )
    admin = next(
        (a for a in settings.administrators if a["active"] and a["telegram_id"] == str(actor.id)),
        None,
    )
    if start:
        if chat != actor.id:
            return None
        if not admin:
            return denied
        return Response(
            "Бот подключён. Открывайте заказы из уведомлений."
            if ru
            else "Bot connected. Open orders from notifications."
        )
    if not admin or chat not in recipients(settings):
        return denied if callback else None
    if chat > 0 and chat != actor.id:
        return denied
    manager = bool(admin["manage_orders"])
    if not manager and not callback:
        return denied
    query = select(TelegramDelivery).where(
        TelegramDelivery.restaurant_id == restaurant.id,
        TelegramDelivery.bot_id == bot.id,
        TelegramDelivery.chat_id == chat,
    )
    if callback:
        match = CALLBACK.fullmatch(callback.data or "")
        if not match or not message.from_user or message.from_user.id != bot.id:
            return denied
        key, expected, action = match.groups()
        if not manager and not action.isdigit():
            return denied
        query = query.where(
            TelegramDelivery.id == UUID(hex=key), TelegramDelivery.message_id == message.message_id
        )
    else:
        assert reply is not None
        query = query.where(
            TelegramDelivery.prompt_id == reply.message_id,
            TelegramDelivery.prompt_actor == actor.id,
        )
    # Same lock ordering as API mutations: order first, then its delivery records.
    oid = await session.scalar(query.with_only_columns(TelegramDelivery.order_id))
    if oid is None:
        return stale if callback else None
    order = await repository.locked_order(session, restaurant.id, oid, None)
    job = await session.scalar(query.with_for_update())
    if not order or not job:
        return stale
    status = Status(order.status)
    reason = None
    if callback:
        if action == "open" or action.isdigit() or CODES.get(expected) != status:
            job.opened = job.opened or manager
            job.page = int(action) if action.isdigit() and CODES.get(expected) == status else 0
            job.generation += 1
            job.attempts = 0
            job.due = now_utc()
            if CODES.get(expected) != status:
                return stale
            return Response("Обновляю заказ" if ru else "Refreshing order")
        target = CODES.get(action)
        if not job.opened or target not in transitions.allowed_transitions(
            status, Fulfillment(order.fulfillment_type)
        ):
            return stale
        if target in REASONS:
            text = (
                f"Заказ №{order.order_number}. Ответьте на это сообщение причиной "
                f"{'отмены' if target == Status.CANCELLED else 'отклонения'} (1–500 символов)."
                if ru
                else f"Order #{order.order_number}. Reply with the reason for "
                f"{'cancellation' if target == Status.CANCELLED else 'rejection'}"
                " (1–500 characters)."
            )
            return Response(text, (job.id, chat, message.message_id, actor.id, status, target))
    else:
        if not job.prompt_until or job.prompt_until <= now_utc() or job.prompt_status != status:
            return stale
        target = Status(job.prompt_target)
        reason = (message.text or "").strip()
        if not 1 <= len(reason) <= 500 or "\x00" in reason or reason.startswith("/"):
            return Response(
                "Ответьте на запрос текстом от 1 до 500 символов."
                if ru
                else "Reply to the prompt with 1–500 characters."
            )
    assert target is not None
    await lifecycle.apply_transition(
        session,
        order,
        target,
        admin=True,
        actor_id=None,
        comment=reason,
        telegram_id=actor.id,
        telegram_name=str(admin["name"]),
    )
    return Response("Статус изменён" if ru else "Status updated")


async def process(db: Sessions, bot: Bot, update: Update, ciphertext: bytes) -> None:
    async with db.begin() as session:
        cursor = await session.get(TelegramCursor, bot.id, with_for_update=True)
        now = now_utc()
        if cursor is None:
            cursor = TelegramCursor(bot_id=bot.id)
            session.add(cursor)
        elif cursor.updated_at > now - timedelta(days=7) and cursor.offset_id > update.update_id:
            return
        response = await handle(session, bot, update, ciphertext)
        cursor.offset_id = update.update_id + 1
        cursor.updated_at = now

    # Receipt and status are committed together. A failed UI acknowledgement never replays a write.
    try:
        async with asyncio.timeout(10):
            if update.callback_query:
                try:
                    await bot.answer_callback_query(
                        update.callback_query.id,
                        text=response.text if response and not response.prompt else None,
                    )
                except Exception:
                    logger.warning("Callback acknowledgement unavailable")
            if response and response.prompt:
                key, chat, original, actor, status, target = response.prompt
                prompt = await bot.send_message(
                    chat,
                    response.text,
                    reply_markup=ForceReply(),
                    reply_parameters=ReplyParameters(message_id=original),
                )
                async with db.begin() as session:
                    job = await session.get(TelegramDelivery, key, with_for_update=True)
                    if job:
                        job.prompt_id = prompt.message_id
                        job.prompt_actor = actor
                        job.prompt_status = status
                        job.prompt_target = target
                        job.prompt_until = now_utc() + timedelta(minutes=10)
            elif response and update.message:
                await bot.send_message(update.message.chat.id, response.text)
    except Exception:
        logger.warning("Telegram acknowledgement unavailable")
