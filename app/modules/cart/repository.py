from collections import defaultdict
from uuid import UUID

from sqlalchemy import Select, delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.cart.models import Cart, CartItem, CartItemModifier
from app.modules.catalog.models import Modifier, Product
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
    if create:
        statement = insert(Cart).values(user_id=user_id, restaurant_id=restaurant_id)
        await session.execute(
            statement.on_conflict_do_nothing(index_elements=[Cart.user_id, Cart.restaurant_id])
        )
    query = (
        select(Cart)
        .where(Cart.user_id == user_id, Cart.restaurant_id == restaurant_id)
        .with_for_update(read=not write)
        .execution_options(populate_existing=True)
    )
    return await session.scalar(query)


async def items(session: AsyncSession, cart: Cart) -> list[CartItem]:
    query = (
        select(CartItem)
        .where(CartItem.cart_id == cart.id)
        .order_by(CartItem.created_at, CartItem.id)
    )
    return list(await session.scalars(query))


async def contents(
    session: AsyncSession, cart: Cart
) -> list[tuple[CartItem, Product, list[Modifier]]]:
    query = (
        select(CartItem, Product, Modifier)
        .select_from(CartItem)
        .join(Product, Product.id == CartItem.product_id)
        .outerjoin(CartItemModifier, CartItemModifier.cart_item_id == CartItem.id)
        .outerjoin(Modifier, Modifier.id == CartItemModifier.modifier_id)
        .where(CartItem.cart_id == cart.id, CartItem.restaurant_id == cart.restaurant_id)
        .order_by(CartItem.created_at, CartItem.id, Modifier.sort_order, Modifier.id)
    )
    products: dict[UUID, tuple[CartItem, Product]] = {}
    choices: dict[UUID, list[Modifier]] = defaultdict(list)
    for row, product, modifier in await session.execute(query):
        products[row.id] = (row, product)
        if modifier is not None:
            choices[row.id].append(modifier)
    return [(row, product, choices[row.id]) for row, product in products.values()]


async def selected_ids(session: AsyncSession, item_id: UUID) -> list[UUID]:
    query = select(CartItemModifier.modifier_id).where(CartItemModifier.cart_item_id == item_id)
    return list(await session.scalars(query))


async def replace_selection(session: AsyncSession, item: CartItem, ids: list[UUID]) -> None:
    await session.flush()
    await session.execute(delete(CartItemModifier).where(CartItemModifier.cart_item_id == item.id))
    session.add_all(
        CartItemModifier(restaurant_id=item.restaurant_id, cart_item_id=item.id, modifier_id=uid)
        for uid in ids
    )


async def clear(session: AsyncSession, cart: Cart) -> None:
    await session.execute(delete(CartItem).where(CartItem.cart_id == cart.id))
