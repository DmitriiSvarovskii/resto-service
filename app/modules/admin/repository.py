from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from sqlalchemy.sql.selectable import CTE

from app.core.errors import AppError
from app.modules.admin import schemas as dto
from app.modules.catalog.models import Category, Modifier, ModifierGroup, Product
from app.modules.catalog.models import ProductModifierGroup as Link
from app.modules.catalog.repository import count_products
from app.modules.orders.models import ACTIVE_STATUSES, Order, OrderItem, OrderStatusHistory
from app.modules.orders.repository import order_rows
from app.modules.users.models import User


async def entry[T: (Category, Product, ModifierGroup, Modifier)](
    session: AsyncSession, rid: UUID, model: type[T], uid: UUID
) -> T:
    row = await session.scalar(select(model).where(model.restaurant_id == rid, model.id == uid))
    if row is None:
        raise AppError(404, "CATALOG_ENTRY_NOT_FOUND", "Объект каталога не найден")
    return row


def branch(rid: UUID, root: UUID) -> CTE:
    tree = (
        select(Category.id)
        .where(Category.id == root, Category.restaurant_id == rid)
        .cte("branch", recursive=True)
    )
    return tree.union_all(
        select(Category.id).where(Category.restaurant_id == rid, Category.parent_id == tree.c.id)
    )


async def categories(
    session: AsyncSession, rid: UUID, active: bool | None, parent: UUID | None
) -> list[Category]:
    query = select(Category).where(Category.restaurant_id == rid)
    if active is not None:
        query = query.where(Category.is_active == active)
    if parent is not None:
        query = query.where(Category.parent_id == parent)
    return list(await session.scalars(query.order_by(Category.sort_order, Category.id)))


async def products(session: AsyncSession, rid: UUID, params: dto.ProductQuery) -> dto.ProductPage:
    query = select(Product).where(Product.restaurant_id == rid)
    if params.category_id is not None:
        query = query.where(Product.category_id.in_(select(branch(rid, params.category_id).c.id)))
    if params.is_active is not None:
        query = query.where(Product.is_active == params.is_active)
    if params.is_available is not None:
        query = query.where(Product.is_available == params.is_available)
    if params.search:
        query = query.where(Product.name.icontains(params.search, autoescape=True))
    total = await count_products(session, query)
    query = query.order_by(Product.sort_order, Product.id)
    query = query.offset((params.page - 1) * params.page_size).limit(params.page_size)
    rows = await session.scalars(query)
    return dto.ProductPage(
        items=[dto.ProductView.model_validate(row) for row in rows],
        total=total,
        page=params.page,
        page_size=params.page_size,
    )


async def groups(
    session: AsyncSession, rid: UUID, product_id: UUID | None = None
) -> list[ModifierGroup]:
    query = select(ModifierGroup).where(ModifierGroup.restaurant_id == rid)
    if product_id is not None:
        await entry(session, rid, Product, product_id)
        query = (
            query.join(Link, Link.modifier_group_id == ModifierGroup.id)
            .where(Link.restaurant_id == rid, Link.product_id == product_id)
            .order_by(Link.sort_order)
        )
    return list(await session.scalars(query.order_by(ModifierGroup.sort_order, ModifierGroup.id)))


async def replace_groups(
    session: AsyncSession, rid: UUID, product_id: UUID, ids: list[UUID]
) -> list[ModifierGroup]:
    await entry(session, rid, Product, product_id)
    query = select(ModifierGroup).where(
        ModifierGroup.restaurant_id == rid, ModifierGroup.id.in_(ids)
    )
    found = {row.id: row for row in await session.scalars(query)}
    if len(found) != len(ids):
        raise AppError(404, "GROUP_NOT_FOUND", "Группа модификаторов не найдена")
    await session.execute(
        delete(Link).where(Link.restaurant_id == rid, Link.product_id == product_id)
    )
    session.add_all(
        Link(restaurant_id=rid, product_id=product_id, modifier_group_id=uid, sort_order=index)
        for index, uid in enumerate(ids)
    )
    await session.flush()
    return [found[uid] for uid in ids]


async def modifiers(
    session: AsyncSession,
    rid: UUID,
    group: UUID | None,
    active: bool | None,
    available: bool | None,
) -> list[Modifier]:
    query = select(Modifier).where(Modifier.restaurant_id == rid)
    if group is not None:
        query = query.where(Modifier.modifier_group_id == group)
    if active is not None:
        query = query.where(Modifier.is_active == active)
    if available is not None:
        query = query.where(Modifier.is_available == available)
    return list(await session.scalars(query.order_by(Modifier.sort_order, Modifier.id)))


async def orders(session: AsyncSession, rid: UUID, params: dto.OrderQuery) -> dto.AdminPage:
    filters = [Order.restaurant_id == rid]
    if params.active_only:
        filters.append(Order.status.in_(ACTIVE_STATUSES))
    if params.status is not None:
        filters.append(Order.status == params.status)
    if params.fulfillment_type is not None:
        filters.append(Order.fulfillment_type == params.fulfillment_type)
    if params.order_number is not None:
        filters.append(Order.order_number == params.order_number)
    if params.date_from is not None:
        filters.append(Order.created_at >= params.date_from)
    if params.date_to is not None:
        filters.append(Order.created_at <= params.date_to)
    total, rows = await order_rows(session, filters, params.page, params.page_size, contacts=True)
    return dto.AdminPage(
        items=[dto.AdminSummary.model_validate(row) for row in rows],
        total=total,
        page=params.page,
        page_size=params.page_size,
    )


async def order(
    session: AsyncSession, rid: UUID, uid: UUID, *, shared_lock: bool = False
) -> Order:
    query = (
        select(Order)
        .where(Order.restaurant_id == rid, Order.id == uid)
        .options(selectinload(Order.items).selectinload(OrderItem.modifiers))
    )
    if shared_lock:
        # Keep status and history consistent across the staff detail queries.
        query = query.with_for_update(read=True, of=Order)
    row = await session.scalar(query)
    if row is None:
        raise AppError(404, "ORDER_NOT_FOUND", "Заказ не найден")
    return row


async def history(session: AsyncSession, rid: UUID, uid: UUID) -> dto.AdminHistory:
    event = OrderStatusHistory
    query = (
        select(event, User.first_name, User.last_name)
        .outerjoin(User, (User.id == event.actor_user_id) & (event.source == "ADMIN"))
        .where(event.restaurant_id == rid, event.order_id == uid)
        .order_by(event.created_at, event.id)
    )
    items: list[dto.AdminEvent] = []
    for row, first, last in await session.execute(query):
        item = dto.AdminEvent.model_validate(row)
        item.actor_name = " ".join(part for part in (first, last) if part).strip() or None
        items.append(item)
    if not items:
        raise AppError(404, "ORDER_NOT_FOUND", "Заказ не найден")
    return dto.AdminHistory(items=items)
