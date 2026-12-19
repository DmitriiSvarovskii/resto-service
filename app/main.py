import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.router import api_router
from app.core.config import Settings
from app.core.errors import AppError, ErrorResponse, register_handlers
from app.core.logging import configure_logging
from app.db.session import build_engine, check_database, get_session

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    config = settings or Settings()

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        configure_logging("DEBUG" if config.debug else config.log_level)
        engine = build_engine(config)
        application.state.sessions = async_sessionmaker(engine, expire_on_commit=False)
        try:
            yield
        finally:
            await engine.dispose()

    application = FastAPI(title=config.app_name, lifespan=lifespan)
    application.state.settings = config
    application.add_middleware(
        CORSMiddleware,
        allow_origins=config.cors_origins,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key"],
    )
    register_handlers(application)
    application.include_router(api_router, prefix=config.api_v1_prefix)

    @application.get("/health", tags=["Infrastructure"])
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @application.get("/ready", tags=["Infrastructure"], responses={503: {"model": ErrorResponse}})
    async def ready(session: Annotated[AsyncSession, Depends(get_session)]) -> dict[str, str]:
        try:
            async with asyncio.timeout(5):
                await check_database(session)
        except Exception as exc:
            logger.warning("Database probe failed: %s", type(exc).__name__)
            raise AppError(503, "DATABASE_UNAVAILABLE", "База данных недоступна") from None
        return {"status": "ready"}

    return application
