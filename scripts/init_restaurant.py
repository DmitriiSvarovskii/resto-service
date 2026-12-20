import asyncio

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.db.session import build_engine
from app.modules.restaurants.service import initialize


async def main() -> None:
    engine = build_engine(Settings.for_write())
    try:
        async with AsyncSession(engine) as session:
            await initialize(session)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
