from collections.abc import Collection
from uuid import UUID

from sqlalchemy import func, select, union_all
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.modules.localization.models import Language, RestaurantLanguage
from app.modules.localization.repository import TABLES
from app.modules.localization.request import SUPPORTED
from app.modules.localization.schemas import (
    LanguageSettings,
    LanguageStats,
    LanguageView,
    RestaurantLanguages,
)
from app.modules.restaurants.models import Restaurant


def validate_codes(codes: Collection[str]) -> None:
    if any(code not in SUPPORTED for code in codes):
        raise AppError(422, "UNSUPPORTED_LANGUAGE", "Неподдерживаемый язык")


async def preference(db: AsyncSession, code: str | None) -> str | None:
    if code is not None:
        validate_codes([code])
        if await db.get(Language, code) is None:
            raise AppError(422, "UNSUPPORTED_LANGUAGE", "Язык не зарегистрирован")
    return code


async def supported(db: AsyncSession) -> list[LanguageView]:
    query = select(Language).where(Language.code.in_(SUPPORTED)).order_by(Language.code)
    return [LanguageView.model_validate(row) for row in await db.scalars(query)]


async def memberships(db: AsyncSession, rid: UUID) -> dict[str, RestaurantLanguage]:
    query = select(RestaurantLanguage).where(RestaurantLanguage.restaurant_id == rid)
    return {row.language_code: row for row in await db.scalars(query)}


async def settings(db: AsyncSession, restaurant: Restaurant) -> RestaurantLanguages:
    rid = restaurant.id
    counts = []
    filled = []
    for owner, (model, _) in TABLES.items():
        key = owner.id if owner is Restaurant else owner.restaurant_id
        counts.append(select(func.count().label("n")).select_from(owner).where(key == rid))
        filled.append(
            select(model.language_code.label("code"), func.count().label("n"))
            .where(model.restaurant_id == rid, model.name.is_not(None))
            .group_by(model.language_code)
        )
    totals = union_all(*counts).subquery()
    total_count = select(func.sum(totals.c.n)).scalar_subquery()
    names = union_all(*filled).subquery()
    amounts = (
        select(names.c.code, func.sum(names.c.n).label("filled"))
        .group_by(names.c.code)
        .subquery()
    )
    query = (
        select(Language, RestaurantLanguage.is_enabled, total_count, amounts.c.filled)
        .select_from(Language)
        .outerjoin(
            RestaurantLanguage,
            (RestaurantLanguage.language_code == Language.code)
            & (RestaurantLanguage.restaurant_id == rid),
        )
        .outerjoin(amounts, amounts.c.code == Language.code)
        .where(Language.code.in_(SUPPORTED))
        .order_by(Language.code)
    )
    result: list[LanguageStats] = []
    for lang, enabled, count, amount in await db.execute(query):
        total = int(count)
        translated = int(amount or 0)
        result.append(
            LanguageStats(
                code=lang.code,
                native_name=lang.native_name,
                is_enabled=bool(enabled),
                total=total,
                translated=translated,
                missing=total - translated,
                percent=round(100 * translated / total, 2) if total else 0,
            )
        )
    return RestaurantLanguages(
        default_language_code=restaurant.default_language_code,
        source_language_code=restaurant.source_language_code,
        languages=result,
    )


async def configure(
    db: AsyncSession, restaurant: Restaurant, patch: LanguageSettings
) -> RestaurantLanguages:
    links = await memberships(db, restaurant.id)
    enabled = {code for code, link in links.items() if link.is_enabled}
    if patch.enabled_language_codes is not None:
        enabled = set(patch.enabled_language_codes)
    default = patch.default_language_code
    if default is None:
        default = restaurant.default_language_code
    validate_codes(enabled | {default})
    if "en" not in enabled:
        raise AppError(422, "ENGLISH_REQUIRED", "Английский язык нельзя отключить")
    if default not in enabled:
        raise AppError(422, "DEFAULT_LANGUAGE_DISABLED", "Включите основной язык ресторана")
    for code, link in links.items():
        link.is_enabled = code in enabled
    for code in enabled - links.keys():
        db.add(RestaurantLanguage(restaurant_id=restaurant.id, language_code=code, is_enabled=True))
    restaurant.default_language_code = default
    await db.flush()
    return await settings(db, restaurant)
