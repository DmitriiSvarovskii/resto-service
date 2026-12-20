from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError

from app.core.errors import AppError
from app.modules.admin.schemas import OrderQuery, RestaurantPatch
from app.modules.analytics.schemas import QueryParams
from app.modules.analytics.service import average, calendar, height, shares, window

TODAY = date(2025, 4, 2)


@pytest.mark.parametrize(
    ("amount", "count", "expected"),
    [
        (5, 2, "2.50"),
        (1001, 2, "500.50"),
        (1000, 3, "333.33"),
        (900, 3, "300.00"),
        (1, 8, "0.13"),
        (0, 0, None),
        (10**40, 2, "5" + "0" * 39 + ".00"),
    ],
)
def test_average(amount: int, count: int, expected: str | None) -> None:
    assert average(Decimal(amount), count) == expected
    assert height(amount, amount) == (10000 if amount else 0)


def test_ranges() -> None:
    cases = [("today", 1), ("last_7_days", 7), ("last_30_days", 30), ("month_to_date", 2)]
    for kind, days in cases:
        start, end = window(QueryParams(period=kind), TODAY)
        assert end == TODAY and (end - start).days == days - 1
    assert window(QueryParams(period="yesterday"), TODAY) == (date(2025, 4, 1),) * 2
    params = QueryParams(period="custom", date_from=date(2025, 1, 1), date_to=TODAY)
    assert window(params, TODAY)[1] == TODAY
    for invalid in (
        QueryParams(date_from=TODAY),
        QueryParams(period="custom"),
        params.model_copy(update={"date_from": date(2024, 12, 31)}),
        params.model_copy(update={"date_from": TODAY, "date_to": TODAY - timedelta(days=1)}),
        params.model_copy(update={"date_to": TODAY + timedelta(days=1)}),
    ):
        with pytest.raises(AppError):
            window(invalid, TODAY)
    with pytest.raises(ValidationError):
        QueryParams.model_validate({"period": "week"})
    with pytest.raises(ValidationError):
        OrderQuery(active_only=True, status="NEW")
    assert shares(0, 0)["DELIVERY"].percent is None
    assert shares(3, 1)["DINE_IN"].percent == "66.7"


@pytest.mark.parametrize(("day", "hours"), [(date(2025, 3, 30), 23), (date(2025, 10, 26), 25)])
def test_dst(day: date, hours: int) -> None:
    zone = ZoneInfo("Europe/Berlin")
    params = QueryParams(period="custom", date_from=day, date_to=day)
    bounds, points, _ = calendar(params, zone, datetime(2026, 1, 1, tzinfo=UTC))
    assert len(set(points)) == len(points) == hours
    assert points[0] == bounds.start_at
    assert points[-1] + timedelta(hours=1) == bounds.end_exclusive
    assert all(point.astimezone(zone).date() == day for point in points)


def test_midnight_and_leap_year() -> None:
    midnight = datetime(2024, 2, 29, 18, 15, tzinfo=UTC)
    zone = ZoneInfo("Asia/Kathmandu")
    bounds, points, _ = calendar(QueryParams(), zone, midnight)
    assert bounds.start_at == bounds.end_exclusive == midnight and not points
    bounds, points, _ = calendar(QueryParams(period="yesterday"), zone, midnight)
    assert bounds.date_from == date(2024, 2, 29) and len(points) == 24
    assert window(QueryParams(period="yesterday"), date(2025, 1, 1))[0] == date(2024, 12, 31)


def test_local_day() -> None:
    now = datetime(2025, 1, 1, 22, 30, tzinfo=UTC)
    for name, day, length in [("Europe/Moscow", 2, 2), ("UTC", 1, 23), ("Asia/Kolkata", 2, 4)]:
        assert RestaurantPatch(timezone=name).timezone == name
        bounds, points, midnight = calendar(QueryParams(), ZoneInfo(name), now)
        assert bounds.date_from.day == day
        assert len(points) == length and points[-1] < now == bounds.end_exclusive < midnight
    for invalid in (None, "", "/etc/localtime", "../UTC", "Mars/Test"):
        with pytest.raises(ValidationError):
            RestaurantPatch(timezone=invalid)
