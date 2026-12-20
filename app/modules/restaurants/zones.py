from functools import lru_cache
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones


@lru_cache(maxsize=1)
def supported() -> tuple[str, ...]:
    return tuple(sorted(available_timezones() - {"localtime", "posixrules"}))


def validate_zone(value: str) -> str:
    if value not in supported():
        raise ValueError("Unknown IANA time zone")
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError("Unavailable time zone") from exc
    return value
