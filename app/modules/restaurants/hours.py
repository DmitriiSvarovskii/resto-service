from datetime import UTC, datetime
from typing import Annotated
from zoneinfo import ZoneInfo

from pydantic import AfterValidator, BaseModel, Field


def distinct_times(value: str) -> str:
    if "-" in value and value[:5] == value[6:]:
        raise ValueError("Choose 24h or closed for equal opening and closing times")
    return value


_CLOCK = r"(?:[01][0-9]|2[0-3]):[0-5][0-9]"
Day = Annotated[
    str,
    Field(pattern=rf"^(?:closed|24h|{_CLOCK}-{_CLOCK})$"),
    AfterValidator(distinct_times),
]
Week = Annotated[list[Day], Field(min_length=7, max_length=7)]


class HoursStatus(BaseModel):
    weekday: int
    current: str | None = None
    opens_today: str | None = None


def status(
    week: list[str] | None, timezone: str, now: datetime | None = None
) -> HoursStatus | None:
    if week is None:
        return None
    local = (now or datetime.now(UTC)).astimezone(ZoneInfo(timezone))
    day = local.weekday()
    clock = local.strftime("%H:%M")
    today, previous = week[day], week[day - 1]
    if today == "24h":
        return HoursStatus(weekday=day, current=today)
    upcoming = None
    if today != "closed":
        start, end = today.split("-")
        if clock >= start and (end < start or clock < end):
            return HoursStatus(weekday=day, current=today)
        if clock < start:
            upcoming = start
    # A shift belongs to its opening day, including Sunday into Monday.
    if "-" in previous:
        start, end = previous.split("-")
        if start > end and clock < end:
            return HoursStatus(weekday=day, current=previous)
    return HoursStatus(weekday=day, opens_today=upcoming)
