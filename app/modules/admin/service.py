from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.modules.admin import repository as repo
from app.modules.admin import schemas as dto
from app.modules.admin_auth.repository import recheck
from app.modules.cart import repository as carts
from app.modules.catalog.models import Category, Modifier, ModifierGroup, Product
from app.modules.restaurants.models import Restaurant, RestaurantSettings
from app.modules.users.models import User
from app.modules.users.service import active, require_admin


async def writable_restaurant(session: AsyncSession, actor: User) -> Restaurant:
    restaurant = await carts.lock_restaurant(session, exclusive=True)
    query = (
        select(User)
        .where(User.id == actor.id)
        .with_for_update(read=True)
        .execution_options(populate_existing=True)
    )
    require_admin(active(await session.scalar(query)))
    await recheck(session, actor.id)
    return restaurant


def apply_fields(
    row: Restaurant | RestaurantSettings | Category | Product | ModifierGroup | Modifier,
    data: dto.Patch,
) -> None:
    for field in data.model_fields_set:
        setattr(row, field, getattr(data, field))


async def update_restaurant(
    session: AsyncSession, row: Restaurant, data: dto.RestaurantPatch
) -> Restaurant:
    apply_fields(row, data)
    if (row.latitude is None) != (row.longitude is None):
        raise AppError(422, "INVALID_COORDINATES", "Укажите обе координаты")
    await session.flush()
    return row


async def update_settings(
    session: AsyncSession, row: RestaurantSettings, data: dto.SettingsPatch
) -> RestaurantSettings:
    apply_fields(row, data)
    await session.flush()
    return row


async def category(
    session: AsyncSession, rid: UUID, data: dto.CategoryPatch, uid: UUID | None = None
) -> Category:
    if data.parent_id is not None:
        await repo.entry(session, rid, Category, data.parent_id)
        if uid is not None:
            tree = repo.branch(rid, uid)
            if await session.scalar(select(tree.c.id).where(tree.c.id == data.parent_id)):
                raise AppError(409, "CATEGORY_CYCLE", "Нельзя создать цикл категорий")
    row = await repo.entry(session, rid, Category, uid) if uid else Category(restaurant_id=rid)
    apply_fields(row, data)
    session.add(row)
    await session.flush()
    return row


async def product(
    session: AsyncSession, rid: UUID, data: dto.ProductPatch, uid: UUID | None = None
) -> Product:
    if data.category_id is not None:
        await repo.entry(session, rid, Category, data.category_id)
    row = await repo.entry(session, rid, Product, uid) if uid else Product(restaurant_id=rid)
    apply_fields(row, data)
    session.add(row)
    await session.flush()
    return row


async def group(
    session: AsyncSession, rid: UUID, data: dto.GroupPatch, uid: UUID | None = None
) -> ModifierGroup:
    row = (
        await repo.entry(session, rid, ModifierGroup, uid)
        if uid
        else ModifierGroup(restaurant_id=rid)
    )
    apply_fields(row, data)
    if row.min_selections > row.max_selections:
        raise AppError(422, "INVALID_SELECTION_LIMITS", "Минимум превышает максимум")
    session.add(row)
    await session.flush()
    return row


async def modifier(
    session: AsyncSession, rid: UUID, data: dto.ModifierPatch, uid: UUID | None = None
) -> Modifier:
    if isinstance(data, dto.ModifierCreate):
        await repo.entry(session, rid, ModifierGroup, data.modifier_group_id)
    row = await repo.entry(session, rid, Modifier, uid) if uid else Modifier(restaurant_id=rid)
    apply_fields(row, data)
    session.add(row)
    await session.flush()
    return row
