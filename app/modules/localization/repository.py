from collections.abc import Collection
from typing import Any
from uuid import UUID

from sqlalchemy import Uuid, any_, bindparam, select
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.catalog.models import Category, Modifier, ModifierGroup, Product
from app.modules.localization.models import (
    CategoryTranslation,
    ModifierGroupTranslation,
    ModifierTranslation,
    ProductTranslation,
    RestaurantLanguage,
    RestaurantTranslation,
)
from app.modules.localization.request import requested
from app.modules.restaurants.models import Restaurant

# Owner, translation and key are fixed by the backend, never supplied by an API caller.
TABLES = {
    Restaurant: (RestaurantTranslation, RestaurantTranslation.restaurant_id),
    Category: (CategoryTranslation, CategoryTranslation.category_id),
    Product: (ProductTranslation, ProductTranslation.product_id),
    ModifierGroup: (ModifierGroupTranslation, ModifierGroupTranslation.modifier_group_id),
    Modifier: (ModifierTranslation, ModifierTranslation.modifier_id),
}
type Owner = Restaurant | Category | Product | ModifierGroup | Modifier
type Translation = (
    RestaurantTranslation
    | CategoryTranslation
    | ProductTranslation
    | ModifierGroupTranslation
    | ModifierTranslation
)
type Translations = dict[UUID, dict[str, Translation]]


async def languages(db: AsyncSession, rid: UUID) -> tuple[str, ...]:
    key = ("content_languages", rid, requested(db))
    if key not in db.info:
        query = (
            select(Restaurant.default_language_code, RestaurantLanguage.language_code)
            .outerjoin(
                RestaurantLanguage,
                (RestaurantLanguage.restaurant_id == Restaurant.id)
                & RestaurantLanguage.is_enabled,
            )
            .where(Restaurant.id == rid)
        )
        rows = (await db.execute(query)).all()
        enabled = {code for _, code in rows}
        preferred = requested(db)
        codes = [preferred] if preferred in enabled else []
        codes.append("en")
        if rows and rows[0][0] in enabled:
            codes.append(rows[0][0])
        db.info[key] = tuple(dict.fromkeys(codes))
    return db.info[key]


async def load(
    db: AsyncSession,
    rid: UUID,
    owner: type[Owner],
    ids: Collection[UUID],
    *,
    raw: bool = False,
) -> Translations:
    if not ids:
        return {}
    model, key = TABLES[owner]
    query = select(model).where(
        model.restaurant_id == rid,
        key == any_(bindparam("owner_ids", list(set(ids)), type_=ARRAY(Uuid()))),
    )
    if not raw:
        codes = await languages(db, rid)
        query = query.where(model.language_code.in_(codes))
    result: Translations = {}
    for row in await db.scalars(query):
        result.setdefault(getattr(row, key.key), {})[row.language_code] = row
    return result


async def fields(
    db: AsyncSession, rid: UUID, owner: type[Owner], ids: Collection[UUID]
) -> dict[UUID, dict[str, str]]:
    rows = await load(db, rid, owner, ids)
    if not rows:
        return {}
    codes = await languages(db, rid)
    result: dict[UUID, dict[str, str]] = {}
    for uid, translations in rows.items():
        values: dict[str, str] = {}
        for code in codes:
            row = translations.get(code)
            if row is None:
                continue
            if row.name and row.name.strip():
                values.setdefault("name", row.name)
            if getattr(row, "description", None) is not None:
                values.setdefault("description", row.description)
        result[uid] = values
    return result


async def localize(
    db: AsyncSession, rid: UUID, owner: type[Owner], views: Collection[Any]
) -> None:
    """Apply only to response DTOs, never to session-bound entities."""
    values = await fields(db, rid, owner, [item.id for item in views])
    for item in views:
        for field, value in values.get(item.id, {}).items():
            setattr(item, field, value)
