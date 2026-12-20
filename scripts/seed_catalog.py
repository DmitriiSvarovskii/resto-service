import asyncio
from decimal import Decimal
from uuid import UUID, uuid5

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.db.session import build_engine
from app.modules.catalog.models import (
    Category,
    Modifier,
    ModifierGroup,
    Product,
    ProductModifierGroup,
)
from app.modules.restaurants.models import Restaurant
from app.modules.restaurants.service import get_restaurant

CATEGORIES = [
    ("pizza", "Пицца", None),
    ("classic", "Классическая пицца", "pizza"),
    ("special", "Авторская пицца", "pizza"),
    ("burgers", "Бургеры", None),
    ("salads", "Салаты", None),
    ("hot", "Горячие блюда", None),
    ("drinks", "Напитки", None),
    ("coffee", "Кофе", "drinks"),
    ("cold", "Холодные напитки", "drinks"),
    ("desserts", "Десерты", None),
]

GROUPS = [
    ("size", "Размер пиццы", 1, 1, [("25 см", 0), ("30 см", 150), ("35 см", 300)]),
    ("extras", "Дополнительные ингредиенты", 0, 2, [("Сыр", 90), ("Грибы", 60), ("Бекон", 100)]),
    ("sauce", "Выбор соуса", 0, 1, [("Чесночный", 0), ("Барбекю", 40)]),
    ("steak", "Степень прожарки", 1, 1, [("Medium rare", 0), ("Medium", 0), ("Well done", 0)]),
    ("volume", "Объём напитка", 1, 1, [("250 мл", 0), ("400 мл", 80)]),
]

PRODUCTS = [
    ("classic", "Маргарита", 450, 320, "size extras"),
    ("classic", "Пепперони", 550, 350, "size extras"),
    ("special", "Груша и горгонзола", 690, 360, "size extras"),
    ("special", "Трюфельная", 790, 340, "size extras"),
    ("burgers", "Чизбургер", 420, 230, "extras sauce"),
    ("burgers", "Двойной бургер", 590, 350, "extras sauce"),
    ("burgers", "Чикенбургер", 390, 240, "sauce"),
    ("salads", "Цезарь с курицей", 420, 240, ""),
    ("salads", "Греческий", 390, 210, ""),
    ("salads", "Салат с креветками", 550, 200, ""),
    ("hot", "Стейк рибай", 1590, 300, "steak sauce"),
    ("hot", "Стейк стриплойн", 1390, 280, "steak sauce"),
    ("hot", "Курица гриль", 590, 320, "sauce"),
    ("hot", "Фетучини с грибами", 540, 280, ""),
    ("coffee", "Капучино", 200, None, "volume"),
    ("coffee", "Латте", 220, None, "volume"),
    ("cold", "Домашний лимонад", 190, None, "volume"),
    ("cold", "Клюквенный морс", 150, None, "volume"),
    ("desserts", "Чизкейк", 320, 140, ""),
    ("desserts", "Тирамису", 350, 150, ""),
    ("desserts", "Брауни", 280, 120, ""),
]


async def seed(session: AsyncSession, restaurant_id: UUID) -> None:
    """Insert missing demo rows inside the caller's transaction."""
    await session.execute(
        select(Restaurant.id).where(Restaurant.id == restaurant_id).with_for_update()
    )

    def key(value: str) -> UUID:
        return uuid5(restaurant_id, "catalog-demo/" + value)

    async def add(model: type, **values: object) -> None:
        row = insert(model).values(restaurant_id=restaurant_id, **values)
        await session.execute(row.on_conflict_do_nothing())

    for index, (code, name, parent) in enumerate(CATEGORIES):
        await add(
            Category,
            id=key(code),
            name=name,
            sort_order=index,
            parent_id=key(parent) if parent else None,
        )
    for index, (code, name, minimum, maximum, options) in enumerate(GROUPS):
        await add(
            ModifierGroup,
            id=key(code),
            name=name,
            sort_order=index,
            min_selections=minimum,
            max_selections=maximum,
        )
        for position, (label, delta) in enumerate(options):
            await add(
                Modifier,
                id=key(f"{code}/{label}"),
                modifier_group_id=key(code),
                name=label,
                sort_order=position,
                price_delta=Decimal(delta),
            )
    for index, (category, name, price, weight, groups) in enumerate(PRODUCTS):
        product_id = key(f"product/{name}")
        await add(
            Product,
            id=product_id,
            category_id=key(category),
            name=name,
            price=Decimal(price),
            weight=weight,
            sort_order=index,
        )
        for position, group in enumerate(groups.split()):
            await add(
                ProductModifierGroup,
                product_id=product_id,
                modifier_group_id=key(group),
                sort_order=position,
            )


async def main() -> None:
    engine = build_engine(Settings.for_write())
    try:
        async with AsyncSession(engine) as session, session.begin():
            restaurant = await get_restaurant(session)
            await seed(session, restaurant.id)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
