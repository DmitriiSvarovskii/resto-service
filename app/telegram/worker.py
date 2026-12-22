"""Single long-polling Aiogram 3 worker, independent from the HTTP application."""

import asyncio
import logging
import signal
from datetime import timedelta
from uuid import UUID

from aiogram import Bot
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.exceptions import TelegramConflictError
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncConnection, async_sessionmaker

from app.core.config import Settings
from app.core.logging import configure_logging
from app.db.session import build_engine
from app.modules.admin.notifications import load, stored_token
from app.modules.orders.models import TelegramCursor
from app.modules.orders.transitions import now_utc
from app.modules.restaurants.models import NotificationSettings, Restaurant, RestaurantSettings
from app.telegram import broadcasts
from app.telegram.actions import process
from app.telegram.delivery import BotSettings, Sessions, deliver

logger = logging.getLogger("telegram_worker")


class ConsumerConflict(Exception):
    """Manual intervention required before polling can resume."""


async def control_state(
    connection: AsyncConnection,
    pid: int,
    bot_id: int | None = None,
) -> tuple[UUID, int, int | None] | None:
    # Query on the connection holding the advisory lock, never across getUpdates.
    control = (
        select(
            func.pg_backend_pid(),
            Restaurant.id,
            RestaurantSettings.restaurant_id,
            NotificationSettings.enabled,
            NotificationSettings.revision,
            TelegramCursor.offset_id,
            TelegramCursor.updated_at,
        )
        .select_from(Restaurant)
        .outerjoin(RestaurantSettings, RestaurantSettings.restaurant_id == Restaurant.id)
        .outerjoin(NotificationSettings, NotificationSettings.restaurant_id == Restaurant.id)
        .outerjoin(TelegramCursor, TelegramCursor.bot_id == bot_id)
        .limit(2)
    )
    async with connection.begin():
        rows = (await connection.execute(control)).all()
    if len(rows) != 1:
        # A missing restaurant must not hide loss of the session lock.
        async with connection.begin():
            backend = await connection.scalar(text("SELECT pg_backend_pid()"))
        if backend != pid:
            raise RuntimeError("Lost worker lock")
        return None
    backend, rid, configured, enabled, revision, offset, updated_at = rows[0]
    if backend != pid:
        raise RuntimeError("Lost worker lock")
    if configured is None or not enabled or revision is None:
        return None
    if not updated_at or updated_at <= now_utc() - timedelta(days=7):
        offset = None
    return rid, revision, offset


async def serve(
    db: Sessions,
    config: Settings,
    bot: Bot,
    current: BotSettings,
    stopping: asyncio.Event,
    connection: AsyncConnection,
    pid: int,
) -> None:
    identity = await bot.get_me()
    if identity.id != bot.id or (identity.username or "").lower() == "resto_bot":
        logger.error("Protected Telegram bot. Configure a separate notification bot.")
        await asyncio.sleep(10)
        return
    if (await bot.get_webhook_info()).url:
        logger.error("Webhook already configured. Refusing to change it.")
        await asyncio.sleep(10)
        return
    logger.info("Notification bot ready")
    stop_delivery = asyncio.Event()
    wake_guests = asyncio.Event()
    sender = asyncio.create_task(deliver(db, bot, current, stop_delivery))
    guest_sender = asyncio.create_task(
        broadcasts.run(db, bot, current, config.media_root, stop_delivery, wake_guests)
    )
    try:
        while not stopping.is_set():
            state = await control_state(connection, pid, bot.id)
            if state is None or state[0] != current.restaurant_id:
                return
            _, revision, offset = state
            if revision != current.audience.revision:
                async with db() as session:
                    if await current.resolve(session, revision) is None:
                        return
            try:
                updates = await bot.get_updates(
                    offset=offset,
                    timeout=3,
                    limit=10,
                    allowed_updates=["message", "callback_query"],
                )
            except TelegramConflictError:
                logger.error("Polling conflict. Stop the other consumer before restarting.")
                raise ConsumerConflict from None
            except Exception:
                logger.warning("Telegram polling unavailable")
                await asyncio.sleep(3)
                continue
            for update in updates:
                if stopping.is_set():
                    return
                await process(db, bot, update, current.ciphertext)
    finally:
        stop_delivery.set()
        wake_guests.set()
        await asyncio.gather(sender, guest_sender)


async def main() -> None:
    configure_logging("INFO")
    # Never emit transport URLs, Update payloads or exception details.
    for name in ("aiogram", "aiohttp", "asyncio"):
        logging.getLogger(name).setLevel(logging.CRITICAL + 1)
    logging.getLogger("apscheduler").setLevel(logging.WARNING)
    config = Settings.for_write()
    engine = build_engine(config, api=True)
    db = async_sessionmaker(engine, expire_on_commit=False)
    stopping = asyncio.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        asyncio.get_running_loop().add_signal_handler(sig, stopping.set)
    try:
        async with engine.connect() as connection:
            if not await connection.scalar(text("SELECT pg_try_advisory_lock(731310017)")):
                logger.error("Another Resto Service Telegram worker holds the lock")
                raise ConsumerConflict
            pid = int(await connection.scalar(text("SELECT pg_backend_pid()")))
            await connection.commit()
            while not stopping.is_set():
                state = await control_state(connection, pid)
                try:
                    if state is not None:
                        async with db() as session:
                            row = await load(session, state[0])
                            if not row.enabled or not row.token_ciphertext:
                                raise RuntimeError("Notification settings unavailable")
                            active = BotSettings(row, row.token_ciphertext)
                            token = stored_token(row, config)
                        async with Bot(token, session=AiohttpSession(timeout=12)) as bot:
                            await serve(db, config, bot, active, stopping, connection, pid)
                        continue
                except ConsumerConflict:
                    raise
                except Exception:
                    logger.error("Worker cycle interrupted. Check bot settings and database.")
                await asyncio.sleep(4)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except ConsumerConflict:
        raise SystemExit(78) from None
    except Exception:
        logging.error("Telegram worker stopped unexpectedly")
        raise SystemExit(1) from None
