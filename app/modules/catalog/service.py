from collections.abc import Sequence
from decimal import Decimal
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.modules.catalog import repository
from app.modules.catalog.models import Category, Modifier, ModifierGroup, Product
from app.modules.catalog.schemas import (
    CategoryView,
    GroupView,
    Menu,
    MenuCategory,
    ModifierView,
    ProductPage,
    ProductView,
)
from app.modules.localization.repository import localize


async def categories(session: AsyncSession, restaurant_id: UUID) -> list[CategoryView]:
    rows = await repository.categories(session, restaurant_id)
    views = [CategoryView.model_validate(row) for row in rows]
    await localize(session, restaurant_id, Category, views)
    return views


async def category(session: AsyncSession, restaurant_id: UUID, category_id: UUID) -> CategoryView:
    rows = await repository.categories(session, restaurant_id, category_id)
    if not rows:
        raise AppError(404, "CATEGORY_NOT_FOUND", "Категория не найдена")
    item = CategoryView.model_validate(rows[0])
    await localize(session, restaurant_id, Category, [item])
    return item


def assemble_cards(
    rows: Sequence[Product], options: Sequence[tuple[UUID, ModifierGroup, Modifier | None]]
) -> dict[UUID, ProductView]:
    items = {row.id: ProductView.model_validate(row) for row in rows}
    for product_id, group, modifier in options:
        attached = items[product_id].modifier_groups
        if not attached or attached[-1].id != group.id:
            attached.append(GroupView.model_validate(group))
        if modifier is not None:
            attached[-1].modifiers.append(ModifierView.model_validate(modifier))
    return items


async def cards(
    session: AsyncSession, restaurant_id: UUID, rows: Sequence[Product], *, translate: bool = True
) -> list[ProductView]:
    if not rows:
        return []
    options = await repository.options(session, restaurant_id, [row.id for row in rows])
    items = assemble_cards(rows, options)
    if translate:
        groups = [group for item in items.values() for group in item.modifier_groups]
        modifiers = [option for group in groups for option in group.modifiers]
        await localize(session, restaurant_id, Product, items.values())
        await localize(session, restaurant_id, ModifierGroup, groups)
        await localize(session, restaurant_id, Modifier, modifiers)
    return list(items.values())


async def menu(session: AsyncSession, restaurant_id: UUID) -> Menu:
    nodes: dict[UUID, MenuCategory] = {}
    products: list[Product] = []
    for row, product_row in await repository.menu_rows(session, restaurant_id):
        if row.id not in nodes:
            nodes[row.id] = MenuCategory.model_validate(row)
        if product_row is not None:
            products.append(product_row)
    await localize(session, restaurant_id, Category, nodes.values())
    roots: list[MenuCategory] = []
    for node in nodes.values():
        if node.parent_id is None:
            roots.append(node)
        else:
            nodes[node.parent_id].children.append(node)
    for item in await cards(session, restaurant_id, products):
        if item.category_id in nodes:
            nodes[item.category_id].products.append(item)
    return Menu(categories=roots)


async def product(
    session: AsyncSession, restaurant_id: UUID, product_id: UUID, *, translate: bool = True
) -> ProductView:
    query = repository.products(restaurant_id).where(Product.id == product_id)
    row = await session.scalar(query)
    if row is None:
        raise AppError(404, "PRODUCT_NOT_FOUND", "Товар не найден")
    return (await cards(session, restaurant_id, [row], translate=translate))[0]


async def page_products(
    session: AsyncSession,
    restaurant_id: UUID,
    category_id: UUID | None,
    is_available: bool | None,
    page: int,
    page_size: int,
) -> ProductPage:
    query = repository.products(restaurant_id, category_id, is_available)
    total = await repository.count_products(session, query)
    rows = await session.scalars(query.offset((page - 1) * page_size).limit(page_size))
    items = await cards(session, restaurant_id, rows.all())
    return ProductPage(items=items, total=total, page=page, page_size=page_size)


def unit_price(item: ProductView, modifier_ids: Sequence[UUID]) -> Decimal:
    """Use a fresh server-side card containing only active groups and modifiers."""
    if not item.is_available:
        raise AppError(409, "PRODUCT_NOT_AVAILABLE", "Товар временно недоступен")
    invalid = AppError(422, "INVALID_MODIFIERS", "Некорректный выбор модификаторов")
    remaining = set(modifier_ids)
    if len(remaining) != len(modifier_ids):
        raise invalid
    total = item.price
    for group in item.modifier_groups:
        selected = [option for option in group.modifiers if option.id in remaining]
        if not group.min_selections <= len(selected) <= group.max_selections:
            raise invalid
        for option in selected:
            if not option.is_available:
                raise invalid
            remaining.remove(option.id)
            total += option.price_delta
    if remaining or total < 0:
        raise invalid
    return total
