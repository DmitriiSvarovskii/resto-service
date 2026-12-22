from uuid import UUID

from sqlalchemy import ARRAY, ColumnElement, Uuid, any_, bindparam, func, select
from sqlalchemy.engine import RowMapping
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.modules.catalog.models import Modifier, ModifierGroup
from app.modules.localization.repository import fields
from app.modules.orders.models import Fulfillment, Order, OrderItem, OrderStatusHistory, Status
from app.modules.orders.schemas import OrderPage, OrderSummary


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
        select(Modifier.id, ModifierGroup.id, ModifierGroup.name)
        .join(ModifierGroup, ModifierGroup.id == Modifier.modifier_group_id)
        .where(
            Modifier.restaurant_id == restaurant_id,
            ModifierGroup.restaurant_id == restaurant_id,
            Modifier.id == any_(bindparam("ids", list(ids), type_=ARRAY(Uuid()))),
        )
    )
    rows = (await session.execute(query)).all()
    names = await fields(session, restaurant_id, ModifierGroup, [gid for _, gid, _ in rows])
    return {uid: names.get(gid, {}).get("name", name) for uid, gid, name in rows}


async def locked_order(
    session: AsyncSession, restaurant_id: UUID, order_id: UUID, owner: UUID | None
) -> Order | None:
    query = select(Order).where(Order.restaurant_id == restaurant_id, Order.id == order_id)
    if owner is not None:
        query = query.where(Order.user_id == owner)
    return await session.scalar(query.with_for_update().execution_options(populate_existing=True))


async def history(
    session: AsyncSession, restaurant_id: UUID, user_id: UUID, order_id: UUID
) -> list[OrderStatusHistory]:
    entry = OrderStatusHistory
    query = (
        select(entry)
        .join(Order, Order.id == entry.order_id)
        .where(
            entry.restaurant_id == restaurant_id,
            entry.order_id == order_id,
            Order.user_id == user_id,
        )
        .order_by(entry.created_at, entry.id)
    )
    return list(await session.scalars(query))


async def page_orders(
    session: AsyncSession,
    restaurant_id: UUID,
    user_id: UUID,
    status: Status | None,
    fulfillment_type: Fulfillment | None,
    page: int,
    page_size: int,
) -> OrderPage:
    filters = [Order.restaurant_id == restaurant_id, Order.user_id == user_id]
    if status is not None:
        filters.append(Order.status == status)
    if fulfillment_type is not None:
        filters.append(Order.fulfillment_type == fulfillment_type)
    total, rows = await order_rows(session, filters, page, page_size)
    items = [
        OrderSummary.model_validate(
            {
                **row,
                "product_names": [
                    name for name in (row["first_name"], row["second_name"]) if name is not None
                ],
            }
        )
        for row in rows
    ]
    return OrderPage(items=items, total=total, page=page, page_size=page_size)


async def order_rows(
    session: AsyncSession,
    filters: list[ColumnElement[bool]],
    page: int,
    page_size: int,
    *,
    contacts: bool = False,
) -> tuple[int, list[RowMapping]]:
    total = await session.scalar(select(func.count(Order.id)).where(*filters))
    extra = (
        [Order.customer_name, Order.customer_phone, Order.table_number, Order.delivery_address]
        if contacts
        else []
    )
    selected = (
        select(
            Order.id,
            Order.order_number,
            Order.status,
            Order.fulfillment_type,
            Order.currency,
            Order.subtotal,
            Order.delivery_fee,
            Order.total,
            Order.cancellation_deadline_at,
            Order.created_at,
            Order.updated_at,
            *extra,
        )
        .where(*filters)
        .order_by(Order.created_at.desc(), Order.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .subquery()
    )
    # Checkout numbers snapshot lines from zero. (order_id, position) is unique.
    names = (
        []
        if contacts
        else [
            func.max(OrderItem.product_name).filter(OrderItem.position == position).label(label)
            for position, label in enumerate(("first_name", "second_name"))
        ]
    )
    query = (
        select(
            selected,
            *names,
            func.count(OrderItem.id).label("total_items"),
            func.sum(OrderItem.quantity).label("total_units"),
        )
        .select_from(selected)
        .join(OrderItem, OrderItem.order_id == selected.c.id)
        .group_by(*selected.c)
        .order_by(selected.c.created_at.desc(), selected.c.id.desc())
    )
    return total or 0, list((await session.execute(query)).mappings())
