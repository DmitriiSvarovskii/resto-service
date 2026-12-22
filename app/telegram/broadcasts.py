"""One calendar tick for all campaigns, independent of order delivery."""

import asyncio
import logging
import re
from collections import OrderedDict
from datetime import timedelta
from io import BytesIO
from pathlib import Path
from zoneinfo import ZoneInfo

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter
from aiogram.types import BufferedInputFile, InlineKeyboardButton, InlineKeyboardMarkup
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from PIL import Image
from sqlalchemy import select, update

from app.core.errors import AppError
from app.modules.admin.broadcast_models import Broadcast
from app.modules.admin.broadcast_models import BroadcastDelivery as Job
from app.modules.admin.broadcasts import add_deliveries, image_path
from app.modules.admin.notifications import menu_label
from app.modules.orders.transitions import now_utc
from app.modules.restaurants.models import NotificationSettings, Restaurant, RestaurantSettings
from app.telegram.delivery import LIMIT, BotSettings, Sessions, due_job, lease, retry_delay

logger = logging.getLogger("telegram_broadcasts")
MAX_AGE = timedelta(minutes=15)


async def schedule(db: Sessions, settings: BotSettings, wake: asyncio.Event) -> None:
    try:
        async with db.begin() as session:
            rid = settings.restaurant_id
            config = (
                await session.execute(
                    select(Restaurant.timezone, NotificationSettings.revision)
                    .select_from(Restaurant)
                    .join(NotificationSettings, NotificationSettings.restaurant_id == Restaurant.id)
                    .join(RestaurantSettings, RestaurantSettings.restaurant_id == Restaurant.id)
                    .where(Restaurant.id == rid, NotificationSettings.enabled)
                )
            ).first()
            if not config:
                return
            audience = await settings.resolve(session, config.revision)
            if not audience or not audience.groups:
                return
            now = now_utc()
            local = now.astimezone(ZoneInfo(config.timezone))
            rows = await session.scalars(
                select(Broadcast)
                .where(
                    Broadcast.restaurant_id == rid,
                    Broadcast.active,
                    Broadcast.send_time == local.strftime("%H:%M"),
                )
                .with_for_update(skip_locked=True)
            )
            campaigns = [row for row in rows if local.weekday() in row.weekdays]
            if not campaigns:
                return
            # Read after acquiring campaign locks, in a fresh READ COMMITTED snapshot.
            run = local.date().isoformat()
            existing = set(
                await session.scalars(
                    select(Job.broadcast_id)
                    .where(Job.broadcast_id.in_([row.id for row in campaigns]), Job.run == run)
                    .distinct()
                )
            )
            for row in campaigns:
                if row.id not in existing:
                    add_deliveries(session, row, run, audience.groups, now)
            queued = bool(session.new)
        if queued:
            wake.set()
    except Exception:
        logger.error("Broadcast calendar check failed")


def jpeg(path: Path) -> bytes:
    # Telegram photos use JPEG, not a WebP document/sticker. Keep WebP on disk.
    with Image.open(path) as source, source.convert("RGBA") as rgba:
        with Image.new("RGB", rgba.size, "white") as photo, BytesIO() as output:
            photo.paste(rgba, mask=rgba.getchannel("A"))
            photo.save(output, "JPEG", quality=85)
            return output.getvalue()


class Photos:
    """Single guest sender, one bot lifetime. Published photo paths are immutable."""

    def __init__(self) -> None:
        self.ids: OrderedDict[Path, str] = OrderedDict()
        self.images: OrderedDict[Path, bytes] = OrderedDict()

    async def send(
        self,
        bot: Bot,
        chat: int,
        path: Path,
        body: str,
        markup: InlineKeyboardMarkup | None = None,
    ) -> None:
        if path in self.ids:
            try:
                await bot.send_photo(
                    chat, self.ids[path], caption=body, parse_mode=None,
                    reply_markup=markup, request_timeout=22,
                )
                self.ids.move_to_end(path)
                return
            except TelegramBadRequest as exc:
                # Only a definite invalid reference permits re-upload in this attempt.
                if not any(
                    key in exc.message.lower()
                    for key in (
                        "wrong file identifier",
                        "wrong remote file",
                        "invalid file id",
                        "file_reference",
                        "file reference",
                        "file_id_invalid",
                    )
                ):
                    raise
                del self.ids[path]
        image = self.images.get(path)
        if image is None:
            image = await asyncio.to_thread(jpeg, path)
            self.images[path] = image
            while len(self.images) > 16 or sum(map(len, self.images.values())) > 8 * 1024**2:
                self.images.popitem(last=False)
        else:
            self.images.move_to_end(path)
        sent = await bot.send_photo(
            chat,
            BufferedInputFile(image, filename="photo.jpg"),
            caption=body,
            reply_markup=markup,
            parse_mode=None,
            request_timeout=22,
        )
        if sent.photo:
            self.ids[path] = sent.photo[-1].file_id
            if len(self.ids) > 128:
                self.ids.popitem(last=False)


async def dispatch(
    db: Sessions, bot: Bot, settings: BotSettings, root: Path, photos: Photos
) -> bool:
    async with db.begin() as session:
        now = now_utc()
        selected = await due_job(session, Job, now, settings)
        if not selected:
            return False
        job, audience = selected
        campaign = (await session.execute(
            select(Broadcast, NotificationSettings.menu_url, Restaurant.default_language_code)
            .select_from(Broadcast)
            .join(Restaurant, Restaurant.id == Broadcast.restaurant_id)
            .join(NotificationSettings, NotificationSettings.restaurant_id == Restaurant.id)
            .where(Broadcast.id == job.broadcast_id, Broadcast.restaurant_id == job.restaurant_id)
        )).one_or_none()
        row, menu_url, language = campaign if campaign else (None, None, None)
        manual = job.run.startswith("m:")
        if (
            not row
            or row.restaurant_id != job.restaurant_id
            or row.revision != job.revision
            or (not manual and not row.active)
        ):
            job.failure = "changed"
        elif str(job.chat_id) not in audience.groups or str(job.chat_id) not in row.groups:
            job.failure = "recipient"
        elif now - job.created_at >= MAX_AGE:
            job.failure = "expired"
        elif row.menu_button and not menu_url:
            job.failure = "menu"
        elif job.attempts >= LIMIT:
            job.failure = "unknown"
        else:
            job.failure = None
        job.updated_at = now
        if job.failure:
            job.state = "failed" if job.failure in {"unknown", "menu"} else "skipped"
            job.due = None
            return True
        try:
            path = image_path(root, row) if row.photo is not None else None
            if path and (
                path.parent != root / "broadcasts" / str(row.restaurant_id) / str(row.id)
                or not re.fullmatch(r"[a-f0-9]{32}\.webp", path.name)
            ):
                raise ValueError("Invalid broadcast photo")
        except (AppError, OSError, RuntimeError, ValueError):
            job.failure = "photo"
            job.state = "failed"
            job.due = None
            return True
        markup = None
        if row.menu_button and menu_url:
            # A direct Mini App URL works in both group and private chats.
            label = menu_label(language or "en")
            markup = InlineKeyboardMarkup(
                inline_keyboard=[[InlineKeyboardButton(text=label, url=menu_url)]]
            )
        lease(job, now)
        job.state = "sending"
        key, attempt, chat, body = job.id, job.attempts, job.chat_id, row.body
        expires = job.created_at + MAX_AGE

    failure = None
    retry = False
    delay = retry_delay(attempt)
    try:
        async with asyncio.timeout(25):
            if path:
                await photos.send(bot, chat, path, body, markup)
            else:
                await bot.send_message(
                    chat, body, parse_mode=None, disable_web_page_preview=True, reply_markup=markup
                )
    except TelegramRetryAfter as exc:
        failure, retry = "limit", True
        delay = max(delay, exc.retry_after)
    except (TelegramForbiddenError, TelegramBadRequest):
        failure = "rejected"
    except (FileNotFoundError, PermissionError, IsADirectoryError, NotADirectoryError):
        failure = "photo"
    except Exception:
        failure, retry = "unknown", True

    finished = now_utc()
    due = min(finished + timedelta(seconds=delay), expires) if retry and attempt < LIMIT else None
    state = "retry" if due else ("failed" if failure else "sent")
    async with db.begin() as session:
        await session.execute(
            update(Job)
            .where(Job.id == key, Job.attempts == attempt, Job.state == "sending")
            .values(updated_at=finished, failure=failure, due=due, state=state)
            .execution_options(synchronize_session=False)
        )
    return True


async def run(
    db: Sessions,
    bot: Bot,
    settings: BotSettings,
    root: Path,
    stop: asyncio.Event,
    wake: asyncio.Event,
) -> None:
    photos = Photos()
    idle = 1
    scheduler = AsyncIOScheduler(timezone="UTC")
    scheduler.add_job(
        schedule,
        "interval",
        seconds=10,
        args=(db, settings, wake),
        next_run_time=now_utc(),
        coalesce=True,
        max_instances=1,
        misfire_grace_time=5,
    )
    scheduler.start()
    try:
        while not stop.is_set():
            try:
                worked = await dispatch(db, bot, settings, root, photos)
            except Exception:
                logger.error("Broadcast queue unavailable")
                worked = False
            if worked:
                idle = 1
                await asyncio.sleep(0.25)
                continue
            if stop.is_set():
                break
            try:
                await asyncio.wait_for(wake.wait(), timeout=idle)
                wake.clear()
                idle = 1
            except TimeoutError:
                idle = min(5, idle * 2)
    finally:
        scheduler.shutdown(wait=False)
