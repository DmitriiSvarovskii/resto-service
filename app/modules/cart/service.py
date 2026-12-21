from decimal import Decimal
from hashlib import sha256
from uuid import UUID

from sqlalchemy import func
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.modules.cart import repository as repo
from app.modules.cart.models import Cart, CartItem
from app.modules.cart.schemas import AddItem, CartView, ChangeItem, ItemView, SelectedModifier
from app.modules.catalog import repository as catalog_repo
from app.modules.catalog import service as catalog
from app.modules.catalog.models import Modifier, Product
from app.modules.catalog.schemas import ProductView
from app.modules.localization.repository import fields, localize
from app.modules.restaurants.hours import status as hours_status
from app.modules.restaurants.models import Restaurant, RestaurantSettings


def selection_key(ids: list[UUID]) -> str:
    return sha256(b"".join(uid.bytes for uid in sorted(ids))).hexdigest()


def limits(settings: RestaurantSettings, count: int, units: int) -> list[str]:
    issues = []
    if count > settings.max_cart_items:
        issues.append("CART_ITEMS_LIMIT")
    if units > settings.max_cart_units:
        issues.append("CART_UNITS_LIMIT")
    return issues


def item_view(
    row: CartItem, product: Product, modifiers: list[Modifier], card: ProductView | None
) -> ItemView:
    issues: list[str] = []
    if card is None:
        issues.append("PRODUCT_INACTIVE" if not product.is_active else "CATEGORY_INACTIVE")
    else:
        try:
            catalog.unit_price(card, [m.id for m in modifiers])
        except AppError as error:
            issues.append(error.error.code)
    if any(not m.is_active or not m.is_available for m in modifiers):
        issues.append("MODIFIER_NOT_AVAILABLE")
    extra = sum((m.price_delta for m in modifiers), Decimal(0))
    unit = product.price + extra
    original = row.unit_price_at_selection
    return ItemView(
        id=row.id,
        product_id=product.id,
        product_name=product.name,
        image_url=product.image_url,
        quantity=row.quantity,
        product_price=product.price,
        selected_modifiers=[SelectedModifier.model_validate(m) for m in modifiers],
        modifiers_total=extra,
        unit_total=unit,
        previous_unit_total=original if original != unit else None,
        item_total=unit * row.quantity,
        is_available=not issues,
        issues=issues,
    )


async def view(
    session: AsyncSession, restaurant: Restaurant, cart: Cart | None, *, translate: bool = True
) -> CartView:
    rows = await repo.contents(session, cart) if cart else []
    cards: dict[UUID, ProductView] = {}
    if rows:
        ids = {row.product_id for row, _, _ in rows}
        query = catalog_repo.products(restaurant.id).where(Product.id.in_(ids))
        products = (await session.scalars(query)).all()
        available = await catalog.cards(session, restaurant.id, products, translate=False)
        cards = {c.id: c for c in available}
    items = [item_view(row, p, mods, cards.get(p.id)) for row, p, mods in rows]
    if translate and items:
        names = await fields(session, restaurant.id, Product, [item.product_id for item in items])
        for item in items:
            item.product_name = names.get(item.product_id, {}).get("name", item.product_name)
        selected = [option for item in items for option in item.selected_modifiers]
        await localize(session, restaurant.id, Modifier, selected)
    units = sum(item.quantity for item in items)
    settings = restaurant.settings
    issues = limits(settings, len(items), units)
    if not items:
        issues.append("CART_EMPTY")
    if any(not item.is_available for item in items):
        issues.append("CART_INVALID_ITEMS")
    if not restaurant.is_active:
        issues.append("RESTAURANT_INACTIVE")
    hours = hours_status(settings.working_hours, restaurant.timezone)
    if not settings.accepting_orders:
        issues.append("RESTAURANT_NOT_ACCEPTING_ORDERS")
    elif hours is not None and hours.current is None:
        issues.append("RESTAURANT_CLOSED")
    if not (settings.delivery_enabled or settings.dine_in_enabled):
        issues.append("NO_FULFILLMENT_METHOD")
    return CartView(
        id=cart.id if cart else None,
        restaurant_id=restaurant.id,
        currency=restaurant.currency,
        version=cart.version if cart else 0,
        updated_at=cart.updated_at if cart else None,
        items=items,
        total_items=len(items),
        total_units=units,
        subtotal=sum((item.item_total for item in items if item.is_available), Decimal(0)),
        can_checkout=not issues,
        issues=issues,
    )


def find_item(rows: list[CartItem], item_id: UUID) -> CartItem:
    for row in rows:
        if row.id == item_id:
            return row
    raise AppError(404, "CART_ITEM_NOT_FOUND", "Позиция не найдена")


async def save_item(
    session: AsyncSession,
    restaurant: Restaurant,
    cart: Cart,
    rows: list[CartItem],
    data: AddItem | ChangeItem,
    source: CartItem | None,
) -> None:
    if isinstance(data, AddItem):
        product_id, quantity, ids = data.product_id, data.quantity, data.modifier_ids
    else:
        assert source is not None
        quantity = data.quantity if data.quantity is not None else source.quantity
        ids = data.modifier_ids
        if ids is None:
            ids = await repo.selected_ids(session, source.id)
        if quantity < source.quantity and selection_key(ids) == source.selection_key:
            source.quantity = quantity
            return
        product_id = source.product_id

    card = await catalog.product(session, restaurant.id, product_id, translate=False)
    price = catalog.unit_price(card, ids)
    key = selection_key(ids)
    target = next(
        (row for row in rows if row.product_id == product_id and row.selection_key == key),
        None,
    )
    before = sum(row.quantity for row in rows)
    units = before + quantity - (source.quantity if source else 0)
    count = len(rows)
    if source is None and target is None:
        count += 1
    elif source is not None and target is not None and target is not source:
        count -= 1
    violations = limits(restaurant.settings, count, units)
    if violations and not (units <= before and (units < before or count < len(rows))):
        raise AppError(409, violations[0], "Превышен лимит корзины")

    if target is not None:
        if target is source:
            target.quantity = quantity
        else:
            target.quantity += quantity
            if source is not None:
                await session.delete(source)
        return
    if source is None:
        source = CartItem(cart_id=cart.id, restaurant_id=restaurant.id, product_id=product_id)
        session.add(source)
    source.quantity = quantity
    source.selection_key = key
    source.unit_price_at_selection = price
    await repo.replace_selection(session, source, ids)


async def change(
    session: AsyncSession,
    user_id: UUID,
    data: AddItem | ChangeItem | None = None,
    item_id: UUID | None = None,
) -> CartView:
    """The caller owns the transaction. No payload means delete one item or clear."""
    restaurant = await repo.lock_restaurant(session)
    cart = await repo.lock_cart(
        session, user_id, restaurant.id, create=isinstance(data, AddItem), write=True
    )
    rows = await repo.items(session, cart) if cart else []
    source = find_item(rows, item_id) if item_id is not None else None
    if cart is not None:
        if data is not None:
            await save_item(session, restaurant, cart, rows, data, source)
        elif source is not None:
            await session.delete(source)
        else:
            await repo.clear(session, cart)
        cart.version += 1
        cart.updated_at = func.clock_timestamp()
        await session.flush()
        await session.refresh(cart)
    return await view(session, restaurant, cart)


async def read(session: AsyncSession, user_id: UUID) -> CartView:
    restaurant = await repo.lock_restaurant(session)
    cart = await repo.lock_cart(session, user_id, restaurant.id, create=False, write=False)
    return await view(session, restaurant, cart)
