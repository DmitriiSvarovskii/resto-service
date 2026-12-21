from collections.abc import Sequence
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.modules.catalog.models import Modifier
from app.modules.localization.repository import TABLES, Owner, load
from app.modules.localization.schemas import TranslationChanges
from app.modules.localization.service import memberships, validate_codes
from app.modules.restaurants.models import Restaurant


async def attach(
    db: AsyncSession, rid: UUID, owner: type[Owner], views: Sequence[Any]
) -> None:
    rows = await load(db, rid, owner, [view.id for view in views], raw=True)
    for view in views:
        for code, row in rows.get(view.id, {}).items():
            values = {"name": row.name}
            if owner is not Modifier:
                values["description"] = row.description
            view.translations[code] = values


async def save(
    db: AsyncSession,
    restaurant: Restaurant,
    row: Owner,
    changes: TranslationChanges | None,
    supplied: set[str],
    was_active: bool | None,
) -> None:
    """Called under the restaurant write lock before commit."""
    rid = restaurant.id
    source = restaurant.source_language_code
    creating = was_active is None
    publishing = row.is_active and not was_active
    originals = supplied & {"name", "description"}
    if not changes and not publishing and (not source or not originals):
        return

    patches = {
        code: patch.model_dump(exclude_unset=True) if patch is not None else None
        for code, patch in (changes or {}).items()
    }
    validate_codes(patches.keys())
    if source and originals:
        current = patches.setdefault(source, {})
        for field in originals:
            value = getattr(row, field)
            if current is None or (field in current and current[field] != value):
                raise AppError(
                    422, "SOURCE_TRANSLATION_CONFLICT", "Исходные поля расходятся с переводом"
                )
            current[field] = value

    if patches:
        links = await memberships(db, rid)
        if patches.keys() - links.keys():
            raise AppError(422, "LANGUAGE_NOT_CONFIGURED", "Сначала включите язык ресторана")

    owner = type(row)
    model, key = TABLES[owner]
    existing = (
        {} if creating else (await load(db, rid, owner, [row.id], raw=True)).get(row.id, {})
    )
    had_english = "en" in existing and bool(existing["en"].name)
    for code, values in patches.items():
        previous = existing.get(code)
        if values is not None and owner is Modifier and "description" in values:
            raise AppError(422, "INVALID_TRANSLATION_FIELD", "У модификатора нет описания")
        if code == source:
            if values is None or ("name" in values and values["name"] is None):
                raise AppError(422, "SOURCE_NAME_REQUIRED", "Исходное название обязательно")
            for field, value in values.items():
                setattr(row, field, value)
            if previous is None:
                values.setdefault("name", row.name)
                if owner is not Modifier:
                    values.setdefault("description", row.description)

        if values is None:
            if previous is not None:
                await db.delete(previous)
                del existing[code]
            continue
        translation = previous
        if translation is None:
            translation = model(restaurant_id=rid, language_code=code)
            setattr(translation, key.key, row.id)
        for field, value in values.items():
            setattr(translation, field, value)
        if translation.name is None and getattr(translation, "description", None) is None:
            if previous is not None:
                await db.delete(previous)
                del existing[code]
            continue
        if previous is None:
            db.add(translation)
            existing[code] = translation

    if row.is_active and (publishing or had_english):
        if "en" not in existing or not existing["en"].name:
            raise AppError(422, "ENGLISH_NAME_REQUIRED", "Укажите английское название")
    await db.flush()
