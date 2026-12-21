from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.modules.localization.models import RestaurantLanguage, RestaurantTranslation
from app.modules.restaurants.models import Restaurant, RestaurantSettings
from app.modules.restaurants.repository import find_restaurants


async def get_restaurant(session: AsyncSession) -> Restaurant:
    rows = await find_restaurants(session)
    if len(rows) != 1 or rows[0].settings is None:
        raise AppError(503, "RESTAURANT_UNAVAILABLE", "Ресторан не настроен")
    return rows[0]


async def initialize(session: AsyncSession) -> None:
    async with session.begin():
        await session.execute(text("LOCK TABLE restaurants IN SHARE ROW EXCLUSIVE MODE"))
        rows = await find_restaurants(session)
        if len(rows) > 1:
            raise RuntimeError("Multiple restaurants found")
        if not rows:
            restaurant = Restaurant(
                name="Resto Service", source_language_code="en", settings=RestaurantSettings()
            )
            session.add(restaurant)
            await session.flush()
            session.add(RestaurantLanguage(restaurant_id=restaurant.id, language_code="en"))
            await session.flush()
            session.add(
                RestaurantTranslation(
                    restaurant_id=restaurant.id, language_code="en", name=restaurant.name
                )
            )
        elif rows[0].settings is None:
            rows[0].settings = RestaurantSettings()
