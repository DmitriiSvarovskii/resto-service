from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.modules.restaurants.models import Restaurant


async def find_restaurants(session: AsyncSession) -> list[Restaurant]:
    statement = select(Restaurant).options(joinedload(Restaurant.settings)).limit(2)
    return list(await session.scalars(statement))
