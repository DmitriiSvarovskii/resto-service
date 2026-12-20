from collections.abc import AsyncIterator

from asyncpg import Connection
from fastapi import Request
from sqlalchemy import event, text
from sqlalchemy.engine.interfaces import AdaptedConnection
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import Settings


async def verify_database(connection: Connection, expected: str) -> None:
    if await connection.fetchval("SELECT current_database()") != expected:
        raise RuntimeError("Unexpected PostgreSQL database")


def build_engine(settings: Settings, *, api: bool = False) -> AsyncEngine:
    server = {"timezone": "UTC"}
    if api:
        server["lock_timeout"] = f"{settings.db_lock_timeout_ms}ms"
    url = settings.connection_url()
    expected = url.database
    if not expected:
        raise ValueError("Database name required")
    engine = create_async_engine(
        url,
        pool_pre_ping=True,
        hide_parameters=True,
        connect_args={"timeout": 5, "server_settings": server},
    )

    @event.listens_for(engine.sync_engine, "connect")
    def check_target(dbapi: AdaptedConnection, record: object) -> None:
        dbapi.run_async(lambda connection: verify_database(connection, expected))

    return engine


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    factory: async_sessionmaker[AsyncSession] = request.app.state.sessions
    async with factory() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise


async def check_database(session: AsyncSession) -> None:
    await session.execute(text("SELECT 1"))
