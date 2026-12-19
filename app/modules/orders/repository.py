from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.modules.catalog.models import Modifier, ModifierGroup
from app.modules.orders.models import Order, OrderItem


async def find(
    session: AsyncSession,
    restaurant_id: UUID,
    user_id: UUID,
    *,
    key: str | None = None,
    order_id: UUID | None = None,
) -> Order | None:
    match = Order.idempotency_key == key if key is not None else Order.id == order_id
    query = (
        select(Order)
        .where(Order.restaurant_id == restaurant_id, Order.user_id == user_id, match)
        .options(selectinload(Order.items).selectinload(OrderItem.modifiers))
    )
    return await session.scalar(query)


async def group_names(
    session: AsyncSession, restaurant_id: UUID, ids: set[UUID]
) -> dict[UUID, str]:
    if not ids:
        return {}
    query = (
        select(Modifier.id, ModifierGroup.name)
        .join(ModifierGroup, ModifierGroup.id == Modifier.modifier_group_id)
        .where(Modifier.restaurant_id == restaurant_id, Modifier.id.in_(ids))
    )
    return {uid: name for uid, name in await session.execute(query)}
