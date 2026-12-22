"""Single long-polling Aiogram 3 worker, independent from the HTTP application."""

import asyncio
import logging
import signal
from datetime import timedelta

from aiogram import Bot
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.exceptions import TelegramConflictError
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncConnection, async_sessionmaker

from app.core.config import Settings
from app.core.logging import configure_logging
from app.db.session import build_engine
from app.modules.admin.notifications import load, stored_token
from app.modules.orders.models import TelegramCursor
from app.modules.orders.transitions import now_utc
from app.modules.restaurants.service import get_restaurant
from app.telegram import broadcasts
from app.telegram.actions import process
from app.telegram.delivery import Sessions, deliver

logger = logging.getLogger("telegram_worker")


async def settings(db: Sessions, config: Settings) -> tuple[bytes, str] | None:
    async with db() as session:
        restaurant = await get_restaurant(session)
        row = await load(session, restaurant.id)
        if row.enabled and row.token_ciphertext:
            return row.token_ciphertext, stored_token(row, config)
    return None


async def heartbeat(connection: AsyncConnection, pid: int) -> None:
    # A reconnect loses the session advisory lock. Exit instead of running two pollers.
    current = await connection.scalar(text("SELECT pg_backend_pid()"))
    await connection.commit()
    if current != pid:
        raise RuntimeError("Lost worker lock")


async def serve(db: Sessions, config: Settings, bot: Bot, ciphertext: bytes,
                stopping: asyncio.Event, connection: AsyncConnection, pid: int) -> None:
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
    sender = asyncio.create_task(deliver(db, bot, ciphertext, stop_delivery))
    guest_sender = asyncio.create_task(broadcasts.run(
        db, bot, ciphertext, config.media_root, stop_delivery
    ))
    try:
        while not stopping.is_set():
            await heartbeat(connection, pid)
            current = await settings(db, config)
            if not current or current[0] != ciphertext:
                return
            async with db() as session:
                cursor = await session.get(TelegramCursor, bot.id)
                offset = (cursor.offset_id if cursor and
                          cursor.updated_at > now_utc() - timedelta(days=7) else None)
            try:
                updates = await bot.get_updates(offset=offset, timeout=3, limit=10,
                                                allowed_updates=["message", "callback_query"])
            except TelegramConflictError:
                logger.error("Polling conflict. Stop the other consumer before restarting.")
                stopping.set()
                return
            except Exception:
                logger.warning("Telegram polling unavailable")
                await asyncio.sleep(3)
                continue
            for update in updates:
                if stopping.is_set():
                    return
                await process(db, bot, update, ciphertext)
    finally:
        stop_delivery.set()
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
                return
            pid = int(await connection.scalar(text("SELECT pg_backend_pid()")))
            await connection.commit()
            while not stopping.is_set():
                await heartbeat(connection, pid)
                try:
                    current = await settings(db, config)
                    if current:
                        ciphertext, token = current
                        async with Bot(token, session=AiohttpSession(timeout=12)) as bot:
                            await serve(db, config, bot, ciphertext, stopping, connection, pid)
                        continue
                except Exception:
                    logger.error("Worker cycle interrupted. Check bot settings and database.")
                await asyncio.sleep(4)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception:
        logging.error("Telegram worker stopped unexpectedly")
        raise SystemExit(1) from None
