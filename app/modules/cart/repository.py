from uuid import UUID

from sqlalchemy import ARRAY, Select, Uuid, any_, bindparam, delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import set_committed_value

from app.modules.cart.models import Cart, CartItem, CartItemModifier
from app.modules.catalog.models import Modifier, Product
from app.modules.catalog.repository import visible_tree
from app.modules.restaurants.models import Restaurant
from app.modules.restaurants.service import get_restaurant


def restaurant_ids() -> Select[tuple[UUID]]:
    return select(Restaurant.id).order_by(Restaurant.id).limit(2)


async def lock_restaurant(session: AsyncSession, *, exclusive: bool = False) -> Restaurant:
    query = restaurant_ids()
    await session.execute(query.with_for_update(read=not exclusive))
    return await get_restaurant(session)


async def lock_cart(
    session: AsyncSession, user_id: UUID, restaurant_id: UUID, *, create: bool, write: bool
) -> Cart | None:
    query = (
        select(Cart)
        .where(Cart.user_id == user_id, Cart.restaurant_id == restaurant_id)
        .with_for_update(read=not write)
        .execution_options(populate_existing=True)
    )
    cart = await session.scalar(query)
    if cart is not None or not create:
        return cart
    # An inserted row is exclusively ours until commit. A concurrent creator may win.
    statement = (
        insert(Cart)
        .values(user_id=user_id, restaurant_id=restaurant_id)
        .on_conflict_do_nothing(index_elements=[Cart.user_id, Cart.restaurant_id])
        .returning(Cart)
    )
    created = await session.scalar(statement)
    if created is not None:
        return created
    return (await session.scalars(query)).one()


async def items(session: AsyncSession, cart: Cart) -> tuple[list[CartItem], dict[UUID, list[UUID]]]:
    query = (
        select(CartItem, CartItemModifier.modifier_id)
        .outerjoin(CartItemModifier, CartItemModifier.cart_item_id == CartItem.id)
        .where(CartItem.cart_id == cart.id, CartItem.restaurant_id == cart.restaurant_id)
        .order_by(CartItem.created_at, CartItem.id)
    )
    rows: dict[UUID, CartItem] = {}
    selections: dict[UUID, list[UUID]] = {}
    for row, modifier_id in await session.execute(query):
        rows[row.id] = row
        selected = selections.setdefault(row.id, [])
        if modifier_id is not None:
            selected.append(modifier_id)
    return list(rows.values()), selections


async def contents(
    session: AsyncSession, cart: Cart
) -> list[tuple[CartItem, Product, UUID | None, list[UUID] | None]]:
    # A single row per line even for a long selection. No lazy relationship reads.
    tree = visible_tree(cart.restaurant_id)
    selected = func.array_agg(CartItemModifier.modifier_id).filter(
        CartItemModifier.modifier_id.is_not(None)
    )
    query = (
        select(CartItem, Product, tree.c.id, selected)
        .select_from(CartItem)
        .join(Product, CartItem.product_id == Product.id)
        .outerjoin(tree, Product.category_id == tree.c.id)
        .outerjoin(CartItemModifier, CartItemModifier.cart_item_id == CartItem.id)
        .where(CartItem.cart_id == cart.id, CartItem.restaurant_id == cart.restaurant_id)
        .group_by(CartItem.id, Product.id, tree.c.id)
        .order_by(CartItem.created_at, CartItem.id)
    )
    return list((await session.execute(query)).tuples())


async def products(
    session: AsyncSession, rid: UUID, ids: set[UUID]
) -> tuple[dict[UUID, Product], list[Product]]:
    # Keep hidden rows for the cart warnings, but never validate them as active cards.
    tree = visible_tree(rid)
    query = (
        select(Product, tree.c.id)
        .outerjoin(tree, Product.category_id == tree.c.id)
        .where(Product.restaurant_id == rid, Product.id.in_(ids))
    )
    rows: dict[UUID, Product] = {}
    visible: list[Product] = []
    for product, category_id in await session.execute(query):
        rows[product.id] = product
        if product.is_active and category_id is not None:
            visible.append(product)
    return rows, visible


async def missing_modifiers(session: AsyncSession, rid: UUID, ids: set[UUID]) -> list[Modifier]:
    query = select(Modifier).where(
        Modifier.restaurant_id == rid,
        Modifier.id == any_(bindparam("ids", list(ids), type_=ARRAY(Uuid()))),
    )
    return list(await session.scalars(query))


async def replace_selection(session: AsyncSession, item: CartItem, ids: list[UUID]) -> None:
    new = item in session.new
    await session.flush()
    if not new:
        await session.execute(
            delete(CartItemModifier).where(CartItemModifier.cart_item_id == item.id)
        )
    session.add_all(
        CartItemModifier(restaurant_id=item.restaurant_id, cart_item_id=item.id, modifier_id=uid)
        for uid in ids
    )


async def advance(session: AsyncSession, cart: Cart) -> Cart:
    await session.flush()
    statement = (
        update(Cart)
        .where(Cart.id == cart.id, Cart.restaurant_id == cart.restaurant_id)
        .values(version=Cart.version + 1, updated_at=func.clock_timestamp())
        .returning(Cart.version, Cart.updated_at)
        .execution_options(synchronize_session=False)
    )
    version, timestamp = (await session.execute(statement)).one()
    # Both values are already persisted. Do not dirty the ORM instance on commit.
    set_committed_value(cart, "version", version)
    set_committed_value(cart, "updated_at", timestamp)
    return cart


async def clear(session: AsyncSession, cart: Cart) -> None:
    await session.execute(delete(CartItem).where(CartItem.cart_id == cart.id))
