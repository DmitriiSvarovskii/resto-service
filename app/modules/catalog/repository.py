from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import Select, and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.selectable import CTE

from app.modules.catalog.models import Category, Modifier, ModifierGroup, Product
from app.modules.catalog.models import ProductModifierGroup as Link


def visible_tree(restaurant_id: UUID) -> CTE:
    roots = select(Category.id, Category.parent_id).where(
        Category.restaurant_id == restaurant_id, Category.parent_id.is_(None), Category.is_active
    )
    tree = roots.cte("visible", recursive=True)
    return tree.union_all(
        select(Category.id, Category.parent_id).where(
            Category.restaurant_id == restaurant_id,
            Category.parent_id == tree.c.id,
            Category.is_active,
        )
    )


async def menu_rows(
    session: AsyncSession, restaurant_id: UUID
) -> Sequence[tuple[Category, Product | None]]:
    # One statement sees the same visible tree for categories and products.
    tree = visible_tree(restaurant_id)
    query = (
        select(Category, Product)
        .select_from(Category)
        .join(tree, tree.c.id == Category.id)
        .outerjoin(
            Product,
            and_(
                Product.restaurant_id == restaurant_id,
                Product.category_id == Category.id,
                Product.is_active,
            ),
        )
        .order_by(Category.sort_order, Category.id, Product.sort_order, Product.id)
    )
    return (await session.execute(query)).tuples().all()


async def categories(
    session: AsyncSession, restaurant_id: UUID, category_id: UUID | None = None
) -> Sequence[Category]:
    tree = visible_tree(restaurant_id)
    query = select(Category).join(tree, tree.c.id == Category.id)
    if category_id is not None:
        query = query.where(Category.id == category_id)
    return (await session.scalars(query.order_by(Category.sort_order, Category.id))).all()


def products(
    restaurant_id: UUID, category_id: UUID | None = None, is_available: bool | None = None
) -> Select[tuple[Product]]:
    tree = visible_tree(restaurant_id)
    if category_id is not None:
        branch = select(tree.c.id).where(tree.c.id == category_id).cte("branch", recursive=True)
        tree = branch.union_all(select(tree.c.id).where(tree.c.parent_id == branch.c.id))
    query = (
        select(Product)
        .join(tree, Product.category_id == tree.c.id)
        .where(Product.restaurant_id == restaurant_id, Product.is_active)
    )
    if is_available is not None:
        query = query.where(Product.is_available == is_available)
    return query.order_by(Product.sort_order, Product.id)


async def count_products(session: AsyncSession, query: Select[tuple[Product]]) -> int:
    ids = query.with_only_columns(Product.id, maintain_column_froms=True).order_by(None)
    count = select(func.count()).select_from(ids.subquery())
    return await session.scalar(count) or 0


async def options(
    session: AsyncSession, restaurant_id: UUID, product_ids: list[UUID]
) -> Sequence[tuple[UUID, ModifierGroup, Modifier | None]]:
    query = (
        select(Link.product_id, ModifierGroup, Modifier)
        .select_from(Link)
        .join(ModifierGroup, ModifierGroup.id == Link.modifier_group_id)
        .outerjoin(
            Modifier,
            and_(
                Modifier.restaurant_id == restaurant_id,
                Modifier.modifier_group_id == ModifierGroup.id,
                Modifier.is_active,
            ),
        )
        .where(
            Link.restaurant_id == restaurant_id,
            Link.product_id.in_(product_ids),
            ModifierGroup.is_active,
        )
        .order_by(
            Link.product_id,
            Link.sort_order,
            ModifierGroup.sort_order,
            ModifierGroup.id,
            Modifier.sort_order,
            Modifier.id,
        )
    )
    return (await session.execute(query)).tuples().all()
