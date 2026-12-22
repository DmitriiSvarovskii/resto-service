"""Guest broadcast configuration, local calendar and outbox creation."""

import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated, Self
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from anyio import to_thread
from PIL import Image
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.validation import SafeText
from app.modules.admin import notifications, photos
from app.modules.admin.broadcast_models import Broadcast
from app.modules.admin.broadcast_models import BroadcastDelivery as Job
from app.modules.orders.transitions import now_utc
from app.modules.restaurants.models import NotificationSettings, Restaurant


class Manual(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(ge=1)
    request_id: UUID


class Draft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: SafeText = Field(min_length=1, max_length=100)
    body: SafeText = Field(min_length=1, max_length=4096)
    groups: list[notifications.GroupId] = Field(min_length=1, max_length=100)
    weekdays: list[Annotated[int, Field(strict=True, ge=0, le=6)]] = Field(
        default_factory=lambda: list(range(7)), min_length=1, max_length=7
    )
    send_time: str = Field(pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")
    active: bool = Field(strict=True)
    menu_button: bool = Field(default=False, strict=True)
    revision: int = Field(ge=0)
    photo_token: UUID | None = None
    remove_photo: bool = False

    @model_validator(mode="after")
    def validate_fields(self) -> Self:
        if (
            not self.name.strip()
            or not self.body.strip()
            or (self.remove_photo and self.photo_token)
        ):
            raise ValueError("Invalid broadcast")
        if any(len(set(values)) != len(values) for values in (self.groups, self.weekdays)):
            raise ValueError("Duplicate selection")
        return self


def guests(settings: NotificationSettings) -> dict[str, str]:
    return {
        str(g["chat_id"]): str(g["name"])
        for g in settings.groups
        if g["active"] and g["kind"] == "guest"
    }


async def find(db: AsyncSession, rid: UUID, uid: UUID, revision: int | None = None) -> Broadcast:
    query = select(Broadcast).where(Broadcast.id == uid, Broadcast.restaurant_id == rid)
    row = await db.scalar(query.with_for_update() if revision is not None else query)
    if not row:
        raise AppError(404, "BROADCAST_MISSING", "Рассылка не найдена")
    if revision is not None and row.revision != revision:
        raise AppError(409, "EDIT_CONFLICT", "Рассылка изменилась")
    return row


def image_path(root: Path, row: Broadcast) -> Path:
    if not row.photo or not row.photo.startswith(
        f"/media/broadcasts/{row.restaurant_id}/{row.id}/"
    ):
        raise AppError(404, "BROADCAST_MISSING", "Фотография не найдена")
    return photos.checked(root, row.photo.removeprefix("/media/"))


def publish(root: Path, row: Broadcast, actor: UUID, token: UUID) -> str:
    try:
        with Image.open(photos.pending(root, row.restaurant_id, actor, token)) as image:
            if max(image.size) > 20 * min(image.size):
                raise AppError(422, "BROADCAST_RATIO", "Недопустимые пропорции")
        return photos.publish(root, row.restaurant_id, actor, row.id, token, "broadcasts")
    except FileNotFoundError as exc:
        raise AppError(409, "PHOTO_EXPIRED", "Повторите загрузку") from exc
    except (ValueError, OSError) as exc:
        raise AppError(503, "PHOTO_STORAGE", "Ошибка хранилища") from exc


async def cleanup(db: AsyncSession, path: Path | None, url: str | None) -> None:
    if not path:
        return
    try:
        if not await db.scalar(select(Broadcast.id).where(Broadcast.photo == url).limit(1)):
            await to_thread.run_sync(path.unlink, True)
    except Exception:
        logging.getLogger(__name__).warning("Broadcast image cleanup deferred")


async def save(
    db: AsyncSession, rid: UUID, uid: UUID, actor: UUID, root: Path, data: Draft
) -> None:
    if data.revision:
        row = await find(db, rid, uid, data.revision)
    else:
        if await db.get(Broadcast, uid):
            raise AppError(409, "EDIT_CONFLICT", "Рассылка уже создана")
        row = Broadcast(id=uid, restaurant_id=rid)
    settings = await notifications.load(db, rid)
    if "menu_button" in data.model_fields_set or not data.revision:
        row.menu_button = data.menu_button
    if row.menu_button and not settings.menu_url:
        raise AppError(422, "BOT_MENU_REQUIRED", "Укажите ссылку на меню в настройках бота")
    allowed = guests(settings)
    keeping_disabled = data.revision and not data.active and data.groups == row.groups
    if not keeping_disabled and not set(data.groups).issubset(allowed):
        raise AppError(422, "BROADCAST_GROUPS", "Выберите активные гостевые группы")
    if (data.photo_token or (row.photo and not data.remove_photo)) and len(data.body) > 1024:
        raise AppError(422, "BROADCAST_CAPTION", "Длинная подпись")
    previous = row.photo
    old_path = image_path(root, row) if previous else None
    row.name, row.body, row.active = data.name.strip(), data.body, data.active
    row.groups, row.weekdays, row.send_time = data.groups, data.weekdays, data.send_time
    row.revision = data.revision + 1
    if data.remove_photo:
        row.photo = None
    if data.photo_token:
        row.photo = await to_thread.run_sync(publish, root, row, actor, data.photo_token)
    current = row.photo
    new_path = image_path(root, row) if data.photo_token else None
    db.add(row)
    try:
        await db.commit()
    except Exception:
        await db.rollback()
        await cleanup(db, new_path, current)
        raise
    if previous != current:
        await cleanup(db, old_path, previous)


async def remove(db: AsyncSession, rid: UUID, uid: UUID, revision: int, root: Path) -> None:
    row = await find(db, rid, uid, revision)
    old = row.photo
    path = image_path(root, row) if old else None
    await db.delete(row)
    await db.commit()
    await cleanup(db, path, old)


async def enqueue(
    db: AsyncSession, row: Broadcast, run: str, allowed: dict[str, str], now: datetime
) -> None:
    # The campaign row lock serializes the entire run, including recipients added later.
    if await db.scalar(select(Job.id).where(Job.broadcast_id == row.id, Job.run == run).limit(1)):
        return
    add_deliveries(db, row, run, allowed, now)


def add_deliveries(
    db: AsyncSession, row: Broadcast, run: str, allowed: dict[str, str], now: datetime
) -> None:
    """Caller holds the campaign lock and has checked the run key."""
    db.add_all(
        [
            Job(
                id=uuid4(),
                restaurant_id=row.restaurant_id,
                broadcast_id=row.id,
                revision=row.revision,
                name=row.name,
                run=run,
                chat_id=int(chat),
                recipient=allowed[chat],
                created_at=now,
                updated_at=now,
                due=now,
                attempts=0,
                state="pending",
            )
            for chat in row.groups
            if chat in allowed
        ]
    )


async def manual(db: AsyncSession, rid: UUID, uid: UUID, data: Manual) -> None:
    row = await find(db, rid, uid, data.revision)
    settings = await notifications.load(db, rid)
    allowed = guests(settings)
    if not settings.enabled or not settings.token_ciphertext:
        raise AppError(409, "BROADCAST_OFF", "Уведомления выключены")
    if not set(row.groups).issubset(allowed):
        raise AppError(422, "BROADCAST_GROUPS", "Проверьте получателей")
    await enqueue(db, row, "m:" + data.request_id.hex, allowed, now_utc())
    await db.commit()


def next_time(row: Broadcast, local: datetime, scheduled: bool) -> datetime | None:
    hour, minute = map(int, row.send_time.split(":"))
    for days in range(15):
        candidate = (local + timedelta(days=days)).replace(
            hour=hour, minute=minute, second=0, microsecond=0
        )
        if candidate.weekday() not in row.weekdays or (not days and scheduled):
            continue
        for fold in (0, 1):
            utc = candidate.replace(fold=fold).astimezone(UTC)
            if (
                utc + timedelta(minutes=1) > local.astimezone(UTC)
                and utc.astimezone(local.tzinfo) == candidate
            ):
                return utc
    return None


async def overview(db: AsyncSession, restaurant: Restaurant) -> dict[str, object]:
    rid = restaurant.id
    local = now_utc().astimezone(ZoneInfo(restaurant.timezone))
    settings = await notifications.load(db, rid)
    allowed = guests(settings)
    enabled = settings.enabled and bool(settings.token_ciphertext)
    rows = await db.scalars(
        select(Broadcast)
        .where(Broadcast.restaurant_id == rid)
        .order_by(Broadcast.name, Broadcast.id)
    )
    today = set(
        await db.scalars(
            select(Job.broadcast_id).where(
                Job.restaurant_id == rid, Job.run == local.date().isoformat()
            )
        )
    )
    ranked = (
        select(
            Job.broadcast_id,
            Job.state,
            Job.updated_at,
            func.dense_rank()
            .over(partition_by=Job.broadcast_id, order_by=Job.created_at.desc())
            .label("rank"),
        )
        .where(Job.restaurant_id == rid)
        .subquery()
    )
    last: dict[UUID, dict[str, datetime | str]] = {}
    for uid, state, when in await db.execute(
        select(ranked.c.broadcast_id, ranked.c.state, func.max(ranked.c.updated_at))
        .where(ranked.c.rank == 1)
        .group_by(ranked.c.broadcast_id, ranked.c.state)
    ):
        info = last.setdefault(uid, {"at": when, "state": state})
        if info["state"] != state:
            info["state"] = "partial"
        previous = info["at"]
        if isinstance(previous, datetime) and when > previous:
            info["at"] = when
    return {
        "timezone": restaurant.timezone,
        "menu_url": settings.menu_url,
        "menu_label": notifications.menu_label(restaurant.default_language_code),
        "enabled": enabled,
        "groups": allowed,
        "items": [
            {
                "id": row.id,
                "name": row.name,
                "body": row.body,
                "revision": row.revision,
                "photo": bool(row.photo),
                "active": row.active,
                "menu_button": row.menu_button,
                "groups": row.groups,
                "send_time": row.send_time,
                "weekdays": row.weekdays,
                "last": last.get(row.id),
                "next": next_time(row, local, row.id in today)
                if enabled and row.active and allowed.keys() & set(row.groups)
                else None,
            }
            for row in rows
        ],
    }


async def history(db: AsyncSession, rid: UUID, page: int) -> list[dict[str, object]]:
    rows = await db.scalars(
        select(Job)
        .where(Job.restaurant_id == rid)
        .order_by(Job.created_at.desc(), Job.id)
        .offset(page * 25)
        .limit(25)
    )
    return [
        {
            "id": j.id,
            "name": j.name,
            "recipient": j.recipient,
            "chat": str(j.chat_id),
            "manual": j.run.startswith("m:"),
            "at": j.updated_at,
            "state": j.state,
            "failure": j.failure,
            "attempts": j.attempts,
        }
        for j in rows
    ]
