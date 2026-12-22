import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from starlette.staticfiles import StaticFiles

from app.api.router import api_router
from app.core.body import BodyLimit
from app.core.config import Settings
from app.core.errors import AppError, ErrorResponse, register_handlers
from app.core.logging import configure_logging
from app.db.session import build_engine, check_database, get_session
from app.modules.admin_auth.cookies import AdminCors
from app.modules.admin_auth.openapi import install_schema
from app.modules.admin_auth.security import PasswordPool, dummy_hash

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    config = settings or Settings()
    config.validate_admin()

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        configure_logging("DEBUG" if config.debug else config.log_level)
        application.state.password_pool = PasswordPool(config.admin_hash_concurrency)
        await asyncio.to_thread(dummy_hash)
        engine = build_engine(config, api=True)
        application.state.sessions = async_sessionmaker(engine, expire_on_commit=False)
        try:
            yield
        finally:
            await engine.dispose()

    application = FastAPI(
        title=config.app_name,
        lifespan=lifespan,
        description=(
            "Размер тела до 128 КиБ, загрузка фото блюда до 20 МиБ. "
            "Денежные значения в ответах — строки целых рупий. "
            "Клиент использует Telegram Bearer JWT. Для /admin нужны cookie панели и роль ADMIN. "
            "503 DATABASE_BUSY означает превышение ожидания блокировки."
        ),
    )
    application.state.settings = config
    application.state.photo_slots = asyncio.Semaphore(1)
    if config.app_env.lower() == "development":
        directory = config.media_root / "products"
        directory.mkdir(parents=True, exist_ok=True)
        application.mount("/media/products", StaticFiles(directory=directory), name="product_media")
    application.add_middleware(BodyLimit, limit=128 * 1024)
    application.add_middleware(AdminCors, config=config)
    register_handlers(application)
    application.include_router(api_router, prefix=config.api_v1_prefix)

    @application.get("/health", tags=["Infrastructure"], responses={413: {"model": ErrorResponse}})
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @application.get(
        "/ready",
        tags=["Infrastructure"],
        responses={413: {"model": ErrorResponse}, 503: {"model": ErrorResponse}},
    )
    async def ready(session: Annotated[AsyncSession, Depends(get_session)]) -> dict[str, str]:
        try:
            async with asyncio.timeout(5):
                await check_database(session)
        except Exception as exc:
            logger.warning("Database probe failed: %s", type(exc).__name__)
            raise AppError(503, "DATABASE_UNAVAILABLE", "База данных недоступна") from None
        return {"status": "ready"}

    install_schema(application, config)
    return application
