from datetime import UTC, date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal, localcontext
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.modules.analytics import repository, schemas
from app.modules.orders.models import Status
from app.modules.restaurants.models import Restaurant

DAY = timedelta(days=1)


def window(params: schemas.QueryParams, today: date) -> tuple[date, date]:
    kind = params.period
    if kind == "custom":
        start, end = params.date_from, params.date_to
        if not start or not end or end > today or start > end or (end - start).days >= 92:
            raise AppError(422, "VALIDATION_ERROR", "Выберите до 92 дней без будущих дат")
        if start == date.min:
            raise AppError(422, "VALIDATION_ERROR", "Дата вне допустимого диапазона")
        return start, end
    if params.date_from or params.date_to:
        raise AppError(422, "VALIDATION_ERROR", "Даты допустимы только для custom")
    if kind == "yesterday":
        return today - DAY, today - DAY
    if kind == "month_to_date":
        return today.replace(day=1), today
    days = {"last_7_days": 7, "last_30_days": 30}.get(kind, 1)
    return today - DAY * (days - 1), today


def calendar(
    params: schemas.QueryParams, zone: ZoneInfo, now: datetime
) -> tuple[schemas.Window, list[datetime], datetime]:
    today = now.astimezone(zone).date()
    first, last = window(params, today)

    def midnight(day: date) -> datetime:
        return datetime.combine(day, time.min, zone).astimezone(UTC)

    start = midnight(first)
    stop = min(now, midnight(last + DAY))
    starts: list[datetime] = []
    if first == last:
        cursor = start
        while cursor < stop:
            starts.append(cursor)
            cursor += timedelta(hours=1)
    else:
        for index in range((last - first).days + 1):
            cursor = midnight(first + DAY * index)
            if cursor < stop and (not starts or cursor > starts[-1]):
                starts.append(cursor)
    period = schemas.Window(
        kind=params.period,
        date_from=first,
        date_to=last,
        start_at=start,
        end_exclusive=stop,
        granularity="hour" if first == last else "day",
    )
    return period, starts, midnight(today + DAY)


def average(amount: Decimal, count: int) -> str | None:
    if not count:
        return None
    with localcontext() as context:
        context.prec = max(50, len(amount.as_tuple().digits) + 25)
        return str((amount / count).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def shares(count: int, deliveries: int) -> dict[str, schemas.Share]:
    percent = (
        (Decimal(deliveries * 100) / count).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
        if count
        else None
    )
    return {
        "DELIVERY": schemas.Share(
            count=deliveries, percent=str(percent) if percent is not None else None
        ),
        "DINE_IN": schemas.Share(
            count=count - deliveries, percent=str(100 - percent) if percent is not None else None
        ),
    }


def height(value: int, peak: int) -> int:
    return (value * 10000 + peak // 2) // peak if peak else 0


async def period(
    session: AsyncSession, restaurant: Restaurant, params: schemas.QueryParams
) -> schemas.Period:
    now = datetime.now(UTC)
    try:
        zone = ZoneInfo(restaurant.timezone)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise AppError(503, "ANALYTICS_TIMEZONE_UNAVAILABLE", "Часовой пояс недоступен") from exc
    bounds, starts, midnight = calendar(params, zone, now)
    data = await repository.period(
        session, restaurant.id, zone.key, bounds.start_at, bounds.end_exclusive, starts
    )
    if data is None:
        raise AppError(409, "ANALYTICS_CHANGED", "Часовой пояс изменён. Обновите обзор")
    peak = int(data["peak"])
    series = []
    for index, row in enumerate(data["series"] or []):
        end = starts[index + 1] if index + 1 < len(starts) else bounds.end_exclusive
        series.append(
            schemas.Point(
                **row,
                start_at=starts[index],
                end_exclusive=end,
                amount_height_bp=height(int(row["completed_amount"]), peak),
            )
        )
    return schemas.Period(
        as_of=now,
        timezone=zone.key,
        currency=data["currency"],
        period=bounds,
        next_local_midnight=midnight,
        summary=schemas.Summary(
            created_count=data["created_count"],
            completed_count=data["completed_count"],
            completed_amount=str(int(data["amount"])),
            items_amount=str(int(data["items"])),
            delivery_amount=str(int(data["fees"])),
            average_check=average(data["amount"], data["completed_count"]),
        ),
        series=series,
        amount_ticks=[
            schemas.Tick(amount=str(value), height_bp=height(value, peak))
            for value in sorted({peak * i // 4 for i in range(5)})
        ],
        status_counts={status: (data["statuses"] or {}).get(status, 0) for status in Status},
        fulfillment=shares(data["created_count"], data["deliveries"]),
        top_products=data["leaders"] or [],
    )


async def live(session: AsyncSession, restaurant: Restaurant) -> schemas.Live:
    data = await repository.live(session, restaurant.id)
    data["recent_orders"] = data["recent_orders"] or []
    lists = data["stop_list"] or {}
    data["stop_list"] = {
        key: lists.get(key, {"count": 0, "items": []}) for key in ("products", "modifiers")
    }
    return schemas.Live.model_validate(data)
