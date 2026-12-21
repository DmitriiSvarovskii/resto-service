from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.modules.localization.repository import languages
from app.modules.restaurants.models import DeliveryArea
from app.modules.restaurants.schemas import AreaView


async def rows(
    session: AsyncSession, rid: UUID, *, active: bool = False, area_id: UUID | None = None
) -> list[DeliveryArea]:
    query = (
        select(DeliveryArea)
        .where(DeliveryArea.restaurant_id == rid)
        .options(selectinload(DeliveryArea.translations))
        .order_by(DeliveryArea.sort_order, DeliveryArea.id)
    )
    if active:
        query = query.where(DeliveryArea.is_active)
    if area_id is not None:
        query = query.where(DeliveryArea.id == area_id)
    return list(await session.scalars(query))


async def available(
    session: AsyncSession, rid: UUID, area_id: UUID | None = None
) -> list[AreaView]:
    codes = await languages(session, rid)
    result = []
    for area in await rows(session, rid, active=True, area_id=area_id):
        names = {t.language_code: t.name for t in area.translations}
        name = next((names[code] for code in codes if names.get(code)), None)
        if name:
            result.append(AreaView(id=area.id, name=name, fee=area.fee))
    return result
