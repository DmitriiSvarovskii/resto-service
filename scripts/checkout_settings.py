"""Temporarily change checkout settings on a dedicated local test database."""

import asyncio
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.db.session import build_engine
from app.modules.restaurants.models import Restaurant, RestaurantSettings


async def change(
    session: AsyncSession,
    expected: tuple[UUID, bool, Decimal] | None = None,
    restore: tuple[UUID, bool, Decimal] | None = None,
) -> tuple[UUID, bool, Decimal]:
    async with session.begin():
        if await session.scalar(text("SELECT current_database()")) != "resto_service_test_db":
            raise SystemExit("Test database required")
        rid = (await session.scalars(select(Restaurant.id).with_for_update())).one()
        query = select(RestaurantSettings).where(RestaurantSettings.restaurant_id == rid)
        row = (await session.scalars(query.with_for_update())).one()
        original = (rid, row.accepting_orders, row.delivery_fee)
        if expected is not None and original != expected:
            raise SystemExit("Settings changed externally. Check test settings manually.")
        if restore is not None:
            row.accepting_orders, row.delivery_fee = restore[1:]
        elif expected is None:
            row.accepting_orders = True
        else:
            row.delivery_fee += Decimal(1)
        return original


async def main() -> None:
    config = Settings(app_env="test")
    if config.connection_url().database != "resto_service_test_db":
        raise SystemExit("Test database required")
    engine = build_engine(config)
    try:
        async with AsyncSession(engine) as session:
            original = await change(session)
            expected = (original[0], True, original[2])
            try:
                print(f"Test settings before checkout: accepting={original[1]}, fee={original[2]}")
                input("Orders enabled. Press Enter after a fresh DELIVERY preview to add 1 RUB.")
                await change(session, expected)
                expected = (original[0], True, original[2] + Decimal(1))
                input("Fee increased. Press Enter to restore original test settings.")
            finally:
                await change(session, expected, original)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
