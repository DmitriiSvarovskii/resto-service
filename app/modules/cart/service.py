from dataclasses import dataclass, field
from decimal import Decimal
from hashlib import sha256
from uuid import UUID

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


@dataclass
class CartLines:
    """Transaction-local state, valid only under the restaurant and cart locks."""

    rows: list[CartItem] = field(default_factory=list)
    selections: dict[UUID, list[UUID]] = field(default_factory=dict)
    products: dict[UUID, Product] = field(default_factory=dict)
    cards: dict[UUID, ProductView] = field(default_factory=dict)
    modifiers: dict[UUID, Modifier] = field(default_factory=dict)

    @classmethod
    async def load(
        cls, session: AsyncSession, cart: Cart, extra: UUID | None = None
    ) -> "CartLines":
        lines = cls()
        rid = cart.restaurant_id
        if extra is not None:
            # POST must also validate a product which may not yet be in the cart.
            lines.rows, lines.selections = await repo.items(session, cart)
            ids = {row.product_id for row in lines.rows}
            ids.add(extra)
            lines.products, visible = await repo.products(session, rid, ids)
        else:
            active: dict[UUID, Product] = {}
            for row, product, category_id, ids_in_row in await repo.contents(session, cart):
                lines.rows.append(row)
                lines.selections[row.id] = ids_in_row or []
                lines.products[product.id] = product
                if product.is_active and category_id is not None:
                    active[product.id] = product
            visible = list(active.values())
        await lines.load_options(session, rid, visible)
        return lines

    async def load_options(self, session: AsyncSession, rid: UUID, visible: list[Product]) -> None:
        if visible:
            options = await catalog_repo.options(session, rid, [p.id for p in visible])
            self.cards = catalog.assemble_cards(visible, options)
            self.modifiers = {m.id: m for _, _, m in options if m is not None}
        # Hidden products and detached/inactive choices still need names, prices and issues.
        selected = {uid for row in self.rows for uid in self.selections[row.id]}
        missing = selected.difference(self.modifiers)
        if missing:
            for modifier in await repo.missing_modifiers(session, rid, missing):
                self.modifiers[modifier.id] = modifier

    def render(self, row: CartItem) -> ItemView:
        selected = sorted(
            (self.modifiers[uid] for uid in self.selections[row.id]),
            key=lambda option: (option.sort_order, option.id),
        )
        return item_view(
            row, self.products[row.product_id], selected, self.cards.get(row.product_id)
        )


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
    session: AsyncSession,
    restaurant: Restaurant,
    cart: Cart | None,
    *,
    translate: bool = True,
    lines: CartLines | None = None,
) -> CartView:
    if lines is None:
        lines = await CartLines.load(session, cart) if cart is not None else CartLines()
    items = [lines.render(row) for row in lines.rows]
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
    lines: CartLines,
    data: AddItem | ChangeItem,
    source: CartItem | None,
) -> None:
    rows = lines.rows
    if isinstance(data, AddItem):
        product_id, quantity, ids = data.product_id, data.quantity, data.modifier_ids
    else:
        assert source is not None
        quantity = data.quantity if data.quantity is not None else source.quantity
        ids = data.modifier_ids
        if ids is None:
            ids = lines.selections[source.id]
        if quantity < source.quantity and selection_key(ids) == source.selection_key:
            source.quantity = quantity
            return
        product_id = source.product_id

    card = lines.cards.get(product_id)
    if card is None:
        raise AppError(404, "PRODUCT_NOT_FOUND", "Товар не найден")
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
                rows.remove(source)
        return
    new = source is None
    if source is None:
        source = CartItem(cart_id=cart.id, restaurant_id=restaurant.id, product_id=product_id)
        session.add(source)
    source.quantity = quantity
    source.selection_key = key
    source.unit_price_at_selection = price
    await repo.replace_selection(session, source, ids)
    lines.selections[source.id] = ids
    if new:
        rows.append(source)
        rows.sort(key=lambda row: (row.created_at, row.id))


async def change(
    session: AsyncSession,
    user_id: UUID,
    data: AddItem | ChangeItem | None = None,
    item_id: UUID | None = None,
    *,
    expected_version: int | None = None,
) -> CartView:
    """The caller owns the transaction. No payload means delete one item or clear."""
    restaurant = await repo.lock_restaurant(session)
    cart = await repo.lock_cart(
        session, user_id, restaurant.id, create=isinstance(data, AddItem), write=True
    )
    if expected_version is not None and expected_version != (cart.version if cart else 0):
        raise AppError(409, "CART_CHANGED", "Состав корзины изменился")
    lines = CartLines()
    if cart is not None and (data is not None or item_id is not None):
        extra = data.product_id if isinstance(data, AddItem) else None
        lines = await CartLines.load(session, cart, extra)
    source = find_item(lines.rows, item_id) if item_id is not None else None
    if cart is not None:
        if data is not None:
            await save_item(session, restaurant, cart, lines, data, source)
        elif source is not None:
            await session.delete(source)
            lines.rows.remove(source)
        else:
            await repo.clear(session, cart)
        cart = await repo.advance(session, cart)
    return await view(session, restaurant, cart, lines=lines)


async def read(session: AsyncSession, user_id: UUID) -> CartView:
    restaurant = await repo.lock_restaurant(session)
    cart = await repo.lock_cart(session, user_id, restaurant.id, create=False, write=False)
    return await view(session, restaurant, cart)
