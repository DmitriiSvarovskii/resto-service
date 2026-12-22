from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.modules.admin import repository as repo
from app.modules.admin import schemas as dto
from app.modules.admin_auth.repository import recheck
from app.modules.cart import repository as carts
from app.modules.catalog.models import Category, Modifier, ModifierGroup, Product
from app.modules.localization.translations import save
from app.modules.restaurants.areas import rows as area_rows
from app.modules.restaurants.models import (
    AreaTranslation,
    DeliveryArea,
    Restaurant,
    RestaurantSettings,
)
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
    for field in data.model_fields_set - {"translations", "delivery_areas", "photo_token"}:
        setattr(row, field, getattr(data, field))


async def update_restaurant(
    session: AsyncSession, row: Restaurant, data: dto.RestaurantPatch
) -> Restaurant:
    apply_fields(row, data)
    if (row.latitude is None) != (row.longitude is None):
        raise AppError(422, "INVALID_COORDINATES", "Укажите обе координаты")
    await save(session, row, row, data.translations, data.model_fields_set, row.is_active)
    await session.flush()
    return row


async def settings_view(session: AsyncSession, row: RestaurantSettings) -> dto.AdminSettings:
    result = dto.AdminSettings.model_validate(row)
    for area in await area_rows(session, row.restaurant_id):
        names = {t.language_code: t.name for t in area.translations}
        result.delivery_areas.append(
            dto.AreaData(
                id=area.id,
                name_ru=names["ru"],
                name_en=names["en"],
                fee=area.fee,
                is_active=area.is_active,
                sort_order=area.sort_order,
            )
        )
    return result


async def update_settings(
    session: AsyncSession, row: RestaurantSettings, data: dto.SettingsPatch
) -> dto.AdminSettings:
    # The router holds the exclusive restaurant lock for the entire update.
    apply_fields(row, data)
    if data.delivery_areas is not None or data.delivery_pricing_mode is not None:
        existing = {a.id: a for a in await area_rows(session, row.restaurant_id)}
        if data.delivery_areas is not None:
            ids = [item.id for item in data.delivery_areas if item.id is not None]
            if len(ids) != len(existing) or set(ids) != set(existing):
                raise AppError(409, "SETTINGS_CHANGED", "Список районов изменился")
            for item in data.delivery_areas:
                if item.id is None:
                    area = DeliveryArea(restaurant_id=row.restaurant_id, translations=[])
                    session.add(area)
                else:
                    area = existing[item.id]
                area.fee, area.is_active, area.sort_order = (
                    item.fee,
                    item.is_active,
                    item.sort_order,
                )
                translations = {t.language_code: t for t in area.translations}
                for code, name in (("ru", item.name_ru), ("en", item.name_en)):
                    if code in translations:
                        translations[code].name = name
                    else:
                        area.translations.append(AreaTranslation(language_code=code, name=name))
            active_area = any(item.is_active for item in data.delivery_areas)
        else:
            active_area = any(area.is_active for area in existing.values())
        if row.delivery_pricing_mode == "AREA" and not active_area:
            raise AppError(422, "ACTIVE_AREA_REQUIRED", "Включите хотя бы один район")
    await session.flush()
    return await settings_view(session, row)


def check_toggle(actor: User, row: Category | Product, change: dto.CatalogToggle) -> None:
    # The authenticated actor comes from get_admin, never from the request body.
    if actor.id != change.expected_user_id:
        raise AppError(401, "ADMIN_SESSION_INVALID", "Сменился пользователь панели")
    current = row.is_available if isinstance(row, Product) else row.is_active
    if row.updated_at != change.expected_updated_at or current != change.expected_value:
        raise AppError(409, "EDIT_CONFLICT", "Запись изменилась")


async def category(
    session: AsyncSession,
    restaurant: Restaurant,
    data: dto.CategoryPatch,
    uid: UUID | None = None,
    *,
    toggle: tuple[User, dto.CatalogToggle] | None = None,
) -> Category:
    rid = restaurant.id
    if data.parent_id is not None:
        await repo.entry(session, rid, Category, data.parent_id)
        if uid is not None:
            tree = repo.branch(rid, uid)
            if await session.scalar(select(tree.c.id).where(tree.c.id == data.parent_id)):
                raise AppError(409, "CATEGORY_CYCLE", "Нельзя создать цикл категорий")
    row = await repo.entry(session, rid, Category, uid) if uid else Category(restaurant_id=rid)
    if toggle is not None:
        check_toggle(toggle[0], row, toggle[1])
    was_active = row.is_active if uid else None
    apply_fields(row, data)
    session.add(row)
    await session.flush()
    await save(session, restaurant, row, data.translations, data.model_fields_set, was_active)
    return row


async def product(
    session: AsyncSession,
    restaurant: Restaurant,
    data: dto.ProductPatch,
    uid: UUID | None = None,
    *,
    toggle: tuple[User, dto.CatalogToggle] | None = None,
) -> tuple[Product, str | None]:
    rid = restaurant.id
    if data.category_id is not None:
        await repo.entry(session, rid, Category, data.category_id)
    row = await repo.entry(session, rid, Product, uid) if uid else Product(restaurant_id=rid)
    if toggle is not None:
        check_toggle(toggle[0], row, toggle[1])
    previous = row.image_url
    was_active = row.is_active if uid else None
    apply_fields(row, data)
    session.add(row)
    await session.flush()
    await save(session, restaurant, row, data.translations, data.model_fields_set, was_active)
    return row, previous


async def group(
    session: AsyncSession, restaurant: Restaurant, data: dto.GroupPatch, uid: UUID | None = None
) -> ModifierGroup:
    rid = restaurant.id
    row = (
        await repo.entry(session, rid, ModifierGroup, uid)
        if uid
        else ModifierGroup(restaurant_id=rid)
    )
    was_active = row.is_active if uid else None
    apply_fields(row, data)
    if row.min_selections > row.max_selections:
        raise AppError(422, "INVALID_SELECTION_LIMITS", "Минимум превышает максимум")
    session.add(row)
    await session.flush()
    await save(session, restaurant, row, data.translations, data.model_fields_set, was_active)
    return row


async def modifier(
    session: AsyncSession, restaurant: Restaurant, data: dto.ModifierPatch, uid: UUID | None = None
) -> Modifier:
    rid = restaurant.id
    if isinstance(data, dto.ModifierCreate):
        await repo.entry(session, rid, ModifierGroup, data.modifier_group_id)
    row = await repo.entry(session, rid, Modifier, uid) if uid else Modifier(restaurant_id=rid)
    was_active = row.is_active if uid else None
    apply_fields(row, data)
    session.add(row)
    await session.flush()
    await save(session, restaurant, row, data.translations, data.model_fields_set, was_active)
    return row
