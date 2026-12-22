"""One calendar tick for all campaigns, independent of order delivery."""

import asyncio
import logging
from datetime import timedelta
from io import BytesIO
from pathlib import Path
from zoneinfo import ZoneInfo

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter
from aiogram.types import BufferedInputFile
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from PIL import Image
from sqlalchemy import select

from app.modules.admin.broadcast_models import Broadcast, BroadcastDelivery as Job
from app.modules.admin.broadcasts import enqueue, guests, image_path
from app.modules.admin.notifications import load
from app.modules.orders.transitions import now_utc
from app.modules.restaurants.service import get_restaurant
from app.telegram.delivery import LIMIT, Sessions, due_job, lease, retry_delay

logger = logging.getLogger("telegram_broadcasts")
MAX_AGE = timedelta(minutes=15)


async def schedule(db: Sessions, ciphertext: bytes) -> None:
    try:
        async with db.begin() as session:
            restaurant = await get_restaurant(session)
            settings = await load(session, restaurant.id)
            if not settings.enabled or settings.token_ciphertext != ciphertext:
                return
            now = now_utc()
            local = now.astimezone(ZoneInfo(restaurant.timezone))
            rows = await session.scalars(
                select(Broadcast).where(Broadcast.restaurant_id == restaurant.id,
                                        Broadcast.active, Broadcast.send_time == local.strftime("%H:%M"))
                .with_for_update(skip_locked=True)
            )
            allowed = guests(settings)
            for row in rows:
                if local.weekday() in row.weekdays:
                    await enqueue(session, row, local.date().isoformat(), allowed, now)
    except Exception:
        logger.error("Broadcast calendar check failed")


def jpeg(path: Path) -> bytes:
    # Telegram photos use JPEG, not a WebP document/sticker. Keep WebP on disk.
    with Image.open(path) as source:
        rgba = source.convert("RGBA")
        photo = Image.new("RGB", rgba.size, "white")
        photo.paste(rgba, mask=rgba.getchannel("A"))
        output = BytesIO()
        photo.save(output, "JPEG", quality=85)
        return output.getvalue()


async def dispatch(db: Sessions, bot: Bot, ciphertext: bytes, root: Path) -> bool:
    async with db.begin() as session:
        now = now_utc()
        job = await due_job(session, Job, now)
        if not job:
            return False
        settings = await load(session, job.restaurant_id)
        if not settings.enabled or settings.token_ciphertext != ciphertext:
            return False
        row = await session.get(Broadcast, job.broadcast_id)
        manual = job.run.startswith("m:")
        if not row or row.restaurant_id != job.restaurant_id or row.revision != job.revision or (
            not manual and not row.active
        ):
            job.failure = "changed"
        elif str(job.chat_id) not in guests(settings) or str(job.chat_id) not in row.groups:
            job.failure = "recipient"
        elif now - job.created_at >= MAX_AGE:
            job.failure = "expired"
        elif job.attempts >= LIMIT:
            job.failure = "unknown"
        else:
            job.failure = None
        job.updated_at = now
        if job.failure:
            job.state = "failed" if job.failure == "unknown" else "skipped"
            job.due = None
            return True
        lease(job, now)
        job.state = "sending"
        key, attempt, chat, body = job.id, job.attempts, job.chat_id, row.body
        path = image_path(root, row) if row.photo else None

    failure = None
    retry = False
    delay = retry_delay(attempt)
    try:
        async with asyncio.timeout(25):
            if path:
                image = await asyncio.to_thread(jpeg, path)
                await bot.send_photo(chat, BufferedInputFile(image, filename="photo.jpg"),
                                     caption=body, parse_mode=None, request_timeout=22)
            else:
                await bot.send_message(chat, body, parse_mode=None, disable_web_page_preview=True)
    except TelegramRetryAfter as exc:
        failure, retry = "limit", True
        delay = max(delay, exc.retry_after)
    except (TelegramForbiddenError, TelegramBadRequest):
        failure = "rejected"
    except (FileNotFoundError, PermissionError):
        failure = "photo"
    except Exception:
        failure, retry = "unknown", True

    async with db.begin() as session:
        current = await session.get(Job, key, with_for_update=True)
        if current and current.attempts == attempt:
            current.updated_at = now_utc()
            current.failure = failure
            current.due = None
            current.state = "failed" if failure else "sent"
            if retry and attempt < LIMIT:
                current.due = min(current.updated_at + timedelta(seconds=delay),
                                  current.created_at + MAX_AGE)
                current.state = "retry"
    return True


async def run(db: Sessions, bot: Bot, ciphertext: bytes, root: Path, stop: asyncio.Event) -> None:
    scheduler = AsyncIOScheduler(timezone="UTC")
    scheduler.add_job(schedule, "interval", seconds=10, args=(db, ciphertext),
                      next_run_time=now_utc(), coalesce=True, max_instances=1, misfire_grace_time=5)
    scheduler.start()
    try:
        while not stop.is_set():
            try:
                worked = await dispatch(db, bot, ciphertext, root)
            except Exception:
                logger.error("Broadcast queue unavailable")
                worked = False
            await asyncio.sleep(0.25 if worked else 1)
    finally:
        scheduler.shutdown(wait=False)
