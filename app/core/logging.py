import logging
from collections.abc import Callable
from typing import Any


def is_asyncpg(name: str) -> bool:
    return name == "asyncpg" or name.startswith("asyncpg.")


class SafeServerLog(logging.Filter):
    """Keep severity and source, never format untrusted diagnostics or exceptions."""

    def filter(self, record: logging.LogRecord) -> bool:
        if is_asyncpg(record.name):
            record.msg = "PostgreSQL driver event"
            if record.levelno >= logging.ERROR:
                record.msg = "PostgreSQL driver error"
        elif record.name == "app.core.errors":
            record.msg = "Unhandled application error"
        elif record.name == "app.main":
            record.msg = "Database probe failed"
        else:
            record.msg = "Server event" if record.levelno < logging.WARNING else "Server diagnostic"
        record.message = record.msg
        record.args = ()
        record.exc_info = None
        record.exc_text = None
        record.stack_info = None
        return True


_safe = SafeServerLog()


class DriverRecordFactory:
    """Sanitize before child handlers, even when propagation is disabled."""

    def __init__(self, previous: Callable[..., logging.LogRecord]) -> None:
        self.previous = previous

    def __call__(self, *args: Any, **kwargs: Any) -> logging.LogRecord:
        record = self.previous(*args, **kwargs)
        if is_asyncpg(record.name):
            _safe.filter(record)
        return record


def configure_logging(level: str) -> None:
    factory = logging.getLogRecordFactory()
    if not isinstance(factory, DriverRecordFactory):
        logging.setLogRecordFactory(DriverRecordFactory(factory))
    logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("app").setLevel(level.upper())
    logging.getLogger("sqlalchemy").setLevel(logging.WARNING)
    logging.getLogger("uvicorn.access").disabled = True
    for name in ("uvicorn.error", "uvicorn.asgi", "asyncio"):
        logging.getLogger(name).addFilter(_safe)
    for handler in logging.getLogger().handlers:
        handler.addFilter(_application_filter)


class ApplicationLog(SafeServerLog):
    def filter(self, record: logging.LogRecord) -> bool:
        if is_asyncpg(record.name) or record.name.startswith(("app.", "sqlalchemy.")):
            return super().filter(record)
        return True


_application_filter = ApplicationLog()
