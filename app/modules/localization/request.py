import re

from sqlalchemy.ext.asyncio import AsyncSession

SUPPORTED = ("en", "ru")
_RANGE = re.compile(
    r"([a-z]{1,8}(?:-[a-z0-9]{1,8})*|\*)"
    r"(?:[ \t]*;[ \t]*q=(0(?:\.[0-9]{0,3})?|1(?:\.0{0,3})?))?",
    re.ASCII | re.IGNORECASE,
)


def negotiate(header: str) -> str:
    ranked: list[tuple[float, str]] = []
    explicit: set[str] = set()
    for part in header.split(","):
        match = _RANGE.fullmatch(part.strip(" \t"))
        if not match:
            return "en"
        code = match[1].lower().split("-", 1)[0]
        quality = float(match[2] or "1")
        if code != "*":
            explicit.add(code)
        if quality > 0 and (code in SUPPORTED or code == "*"):
            ranked.append((quality, code))
    for _, code in sorted(ranked, key=lambda pair: -pair[0]):
        if code == "*":
            fallback = next((lang for lang in SUPPORTED if lang not in explicit), None)
            if fallback is not None:
                return fallback
        else:
            return code
    return "en"


def requested(session: AsyncSession) -> str:
    return session.info.get("request_language", "en")
