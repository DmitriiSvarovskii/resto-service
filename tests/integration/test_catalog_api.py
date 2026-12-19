from collections.abc import AsyncIterator
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import event, insert, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.db.session import get_session
from app.modules.catalog import service
from app.modules.catalog.models import (
    Category,
    Modifier,
    ModifierGroup,
    Product,
    ProductModifierGroup,
)
from app.modules.catalog.router import restaurant_id
from app.modules.restaurants.models import Restaurant, RestaurantSettings
from scripts.seed_catalog import seed

pytestmark = pytest.mark.integration
API = "/api/v1"


@pytest.fixture
async def catalog(
    application: FastAPI, client: AsyncClient
) -> AsyncIterator[tuple[AsyncSession, UUID]]:
    async with application.state.sessions() as session, session.begin():
        assert await session.scalar(text("SELECT current_database()")) == "resto_service_test_db"
        restaurant = Restaurant(name="Test", settings=RestaurantSettings())
        session.add(restaurant)
        await session.flush()
        rid = restaurant.id
        await seed(session, rid)
        application.dependency_overrides[get_session] = lambda: session
        application.dependency_overrides[restaurant_id] = lambda: rid
        try:
            yield session, rid
        finally:
            application.dependency_overrides.pop(get_session)
            application.dependency_overrides.pop(restaurant_id)
            await session.rollback()


async def test_menu(client: AsyncClient, catalog: tuple[AsyncSession, UUID]) -> None:
    session, rid = catalog
    roots = (await client.get(f"{API}/menu")).json()["categories"]
    assert [row["name"] for row in roots] == [
        "Пицца",
        "Бургеры",
        "Салаты",
        "Горячие блюда",
        "Напитки",
        "Десерты",
    ]
    pizza = roots[0]
    child = pizza["children"][0]
    assert child["parent_id"] == pizza["id"]
    categories = (await client.get(f"{API}/categories")).json()
    assert len(categories) == 10
    detail = await client.get(f"{API}/categories/{child['id']}")
    assert detail.json()["name"] == child["name"]
    first, second = child["products"]
    assert first["modifier_groups"][0]["id"] == second["modifier_groups"][0]["id"]
    card = await client.get(f"{API}/products/{first['id']}")
    assert card.json() == first
    assert "restaurant_id" not in first
    params = {"category_id": pizza["id"], "page_size": 1}
    page = (await client.get(f"{API}/products", params=params)).json()
    assert page["total"] == 4 and page["items"] == [first]
    assert page["total_pages"] == 4
    params["page"] = 2
    assert (await client.get(f"{API}/products", params=params)).json()["items"] == [second]
    assert (await client.get(f"{API}/products?page_size=101")).status_code == 422
    await session.execute(update(Product).where(Product.id == UUID(first["id"])).values(price=777))
    await seed(session, rid)
    result = (await client.get(f"{API}/products")).json()
    assert result["total"] == 21 and len(result["items"]) == 20
    assert result["total_pages"] == 2
    empty = (await client.get(f"{API}/products?category_id={uuid4()}")).json()
    assert empty["items"] == [] and empty["total"] == empty["total_pages"] == 0
    beyond = (await client.get(f"{API}/products?page=3")).json()
    assert beyond["items"] == [] and beyond["total_pages"] == 2
    assert result["items"][0]["price"] == "777"
    settings = await session.scalar(
        select(RestaurantSettings).where(RestaurantSettings.restaurant_id == rid)
    )
    assert settings is not None and not settings.accepting_orders


async def test_batch_and_order(catalog: tuple[AsyncSession, UUID]) -> None:
    session, rid = catalog
    await session.execute(update(Product).where(Product.restaurant_id == rid).values(sort_order=1))
    connection = (await session.connection()).sync_connection
    statements: list[str] = []

    def record(*args: object) -> None:
        statements.append(str(args[2]))

    event.listen(connection, "before_cursor_execute", record)
    try:
        await service.menu(session, rid)
        assert len(statements) == 3
    finally:
        event.remove(connection, "before_cursor_execute", record)
    page = await service.page_products(session, rid, None, None, 1, 100)
    ids = [row.id for row in page.items]
    assert ids == sorted(ids)


async def test_visibility(client: AsyncClient, catalog: tuple[AsyncSession, UUID]) -> None:
    session, rid = catalog
    roots = (await client.get(f"{API}/menu")).json()["categories"]
    node = roots[0]["children"][0]
    first, second = node["products"]
    pid = UUID(first["id"])
    await session.execute(update(Product).where(Product.id == pid).values(is_available=False))
    result = (await client.get(f"{API}/products?is_available=false")).json()
    assert result["total"] == 1 and not result["items"][0]["is_available"]
    assert (await client.get(f"{API}/products?is_available=true")).json()["total"] == 20
    await session.execute(update(Product).where(Product.id == pid).values(is_active=False))
    assert (await client.get(f"{API}/products/{pid}")).status_code == 404
    root = UUID(roots[0]["id"])
    await session.execute(update(Category).where(Category.id == root).values(is_active=False))
    assert (await client.get(f"{API}/categories/{node['id']}")).status_code == 404
    assert (await client.get(f"{API}/products/{second['id']}")).status_code == 404
    assert len((await service.menu(session, rid)).categories) == 5
    assert (await client.get(f"{API}/products")).json()["total"] == 17


async def test_options(catalog: tuple[AsyncSession, UUID]) -> None:
    session, rid = catalog
    menu = await service.menu(session, rid)
    pizza = menu.categories[0].children[0].products[0]
    burger = menu.categories[1].products[0]
    size, extras = pizza.modifier_groups
    selected = size.modifiers[0].id
    sauce = burger.modifier_groups[1].modifiers[0].id
    with pytest.raises(AppError):
        service.unit_price(pizza, [selected, sauce])
    extra = extras.modifiers[0].id
    await session.execute(update(Modifier).where(Modifier.id == extra).values(is_available=False))
    card = await service.product(session, rid, pizza.id)
    assert not card.modifier_groups[1].modifiers[0].is_available
    with pytest.raises(AppError):
        service.unit_price(card, [selected, extra])
    await session.execute(update(Modifier).where(Modifier.id == extra).values(is_active=False))
    card = await service.product(session, rid, pizza.id)
    assert len(card.modifier_groups[1].modifiers) == 2
    await session.execute(
        update(ModifierGroup).where(ModifierGroup.id == extras.id).values(is_active=False)
    )
    card = await service.product(session, rid, pizza.id)
    assert len(card.modifier_groups) == 1
    with pytest.raises(AppError):
        service.unit_price(card, [selected, extra])


async def test_constraints(catalog: tuple[AsyncSession, UUID]) -> None:
    session, rid = catalog
    root = (await service.menu(session, rid)).categories[0]
    child = root.children[0]
    item = child.products[0]
    group = item.modifier_groups[0]
    other = Restaurant(id=uuid4(), name="Other", settings=RestaurantSettings())
    session.add(other)
    await session.flush()
    await seed(session, other.id)
    foreign = (await service.menu(session, other.id)).categories[0]
    foreign_item = foreign.children[0].products[0]
    with pytest.raises(AppError):
        await service.product(session, rid, foreign_item.id)
    assert len(await service.categories(session, rid)) == 10
    link = insert(ProductModifierGroup).values(restaurant_id=rid, product_id=item.id)
    for statement in [
        update(Category).where(Category.id == root.id).values(parent_id=root.id),
        update(Category).where(Category.id == root.id).values(parent_id=child.id),
        update(Category).where(Category.id == root.id).values(parent_id=foreign.id),
        update(Product).where(Product.id == item.id).values(category_id=foreign.id),
        update(Product).where(Product.id == item.id).values(price=Decimal("3.01")),
        update(Modifier).where(Modifier.restaurant_id == rid).values(price_delta=Decimal("0.5")),
        update(ModifierGroup).where(ModifierGroup.id == group.id).values(min_selections=2),
        update(ModifierGroup).where(ModifierGroup.id == group.id).values(min_selections=-1),
        link.values(modifier_group_id=group.id),
        link.values(modifier_group_id=foreign_item.modifier_groups[0].id),
    ]:
        with pytest.raises(IntegrityError):
            async with session.begin_nested():
                await session.execute(statement)
