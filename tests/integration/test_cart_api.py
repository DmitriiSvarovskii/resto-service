import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.core.config import Settings
from app.modules.auth.service import issue_token
from app.modules.cart import repository
from app.modules.cart.models import Cart, CartItem, CartItemModifier
from app.modules.catalog.models import (
    Category,
    Modifier,
    ModifierGroup,
    Product,
    ProductModifierGroup,
)
from app.modules.catalog.service import menu
from app.modules.restaurants.models import Restaurant, RestaurantSettings
from app.modules.users.models import User
from scripts.seed_catalog import seed

pytestmark = pytest.mark.integration
CART = "/api/v1/cart"
ITEMS = CART + "/items"


@dataclass
class Store:
    session: AsyncSession
    rid: UUID
    other: UUID
    first: dict[str, str]
    second: dict[str, str]
    pizza: str
    dessert: str
    small: str
    large: str
    cheese: str
    root: UUID
    group: UUID

    async def configure(self, **values: object) -> None:
        query = update(RestaurantSettings).where(RestaurantSettings.restaurant_id == self.rid)
        await self.session.execute(query.values(**values))
        await self.session.commit()


@pytest.fixture
async def store(
    application: FastAPI,
    client: AsyncClient,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[Store]:
    async with application.state.sessions() as db:
        assert await db.scalar(text("SELECT current_database()")) == "resto_service_test_db"
        ids = [uuid4(), uuid4()]
        users = [uuid4(), uuid4()]
        for rid, uid in zip(ids, users, strict=True):
            db.add(Restaurant(id=rid, name="Test", settings=RestaurantSettings()))
            db.add(User(id=uid, first_name="Test", telegram_id=2**52 + uuid4().int % 2**50))
        await db.flush()
        await seed(db, ids[0])
        roots = (await menu(db, ids[0])).categories
        pizza = roots[0].children[0].products[0]
        size, extras = pizza.modifier_groups
        headers = [
            {"Authorization": "Bearer " + issue_token(uid, settings).access_token} for uid in users
        ]
        data = Store(
            db,
            *ids,
            *headers,
            str(pizza.id),
            str(roots[-1].products[0].id),
            str(size.modifiers[0].id),
            str(size.modifiers[1].id),
            str(extras.modifiers[0].id),
            roots[0].id,
            extras.id,
        )

        async def restaurant(session: AsyncSession) -> Restaurant:
            query = select(Restaurant).options(joinedload(Restaurant.settings))
            return (await session.scalars(query.where(Restaurant.id == data.rid))).one()

        monkeypatch.setattr(repository, "get_restaurant", restaurant)
        client.headers.update(data.first)
        await db.commit()
        try:
            yield data
        finally:
            await db.rollback()
            for model in (
                Cart,
                ProductModifierGroup,
                Modifier,
                ModifierGroup,
                Product,
                Category,
                RestaurantSettings,
            ):
                await db.execute(delete(model).where(model.restaurant_id.in_(ids)))
            await db.execute(delete(Restaurant).where(Restaurant.id.in_(ids)))
            await db.execute(delete(User).where(User.id.in_(users)))
            await db.commit()


async def test_cart_lifecycle(client: AsyncClient, store: Store) -> None:
    result = (await client.get(CART)).json()
    assert result["id"] is None and result["items"] == [] and result["subtotal"] == "0"
    assert not result["can_checkout"]
    body = {"product_id": store.dessert, "quantity": 2}
    result = (await client.post(ITEMS, json=body)).json()
    assert result["subtotal"] == "640" and result["total_units"] == 2
    assert "RESTAURANT_NOT_ACCEPTING_ORDERS" in result["issues"]
    assert (await client.get(CART)).json() == result
    await store.configure(accepting_orders=True)
    assert (await client.get(CART)).json()["can_checkout"]
    path = ITEMS + "/" + result["items"][0]["id"]
    assert (await client.patch(path, json={"quantity": 0})).status_code == 422
    assert (await client.patch(path, json={"quantity": 3})).json()["subtotal"] == "960"
    assert (await client.get(CART, headers=store.second)).json()["items"] == []
    response = await client.patch(path, headers=store.second, json={"quantity": 2})
    assert response.status_code == 404
    assert (await client.delete(path, headers=store.second)).status_code == 404
    store.rid, store.other = store.other, store.rid
    assert (await client.get(CART)).json()["items"] == []
    assert (await client.post(ITEMS, json=body)).status_code == 404
    assert (await client.delete(path)).status_code == 404
    store.rid, store.other = store.other, store.rid
    assert (await client.delete(path)).json()["items"] == []


async def test_configurations(client: AsyncClient, store: Store) -> None:
    body = {"product_id": store.pizza}
    assert (await client.post(ITEMS, json=body)).status_code == 422
    choices = [store.small, store.cheese]
    for ids in [choices, choices[::-1], [store.large]]:
        result = (await client.post(ITEMS, json={**body, "modifier_ids": ids})).json()
    assert result["total_items"] == 2 and result["total_units"] == 3
    first, second = result["items"]
    assert first["modifiers_total"] == "90" and first["item_total"] == "1080"
    assert second["unit_total"] == "600"
    path = ITEMS + "/" + second["id"]
    for ids in [[], [store.large, store.large]]:
        assert (await client.patch(path, json={"modifier_ids": ids})).status_code == 422
    result = (await client.patch(path, json={"modifier_ids": choices})).json()
    assert result["total_items"] == 1 and result["subtotal"] == "1620"
    path = ITEMS + "/" + first["id"]
    result = (await client.patch(path, json={"modifier_ids": [store.small]})).json()
    assert result["subtotal"] == "1350"
    assert (await client.delete(CART)).json()["items"] == []
    query = select(CartItemModifier).where(CartItemModifier.restaurant_id == store.rid)
    assert await store.session.scalar(query) is None


async def test_limits(client: AsyncClient, store: Store) -> None:
    await store.configure(max_cart_items=1, max_cart_units=4)
    body = {"product_id": store.dessert, "quantity": 3}
    result = (await client.post(ITEMS, json=body)).json()
    path = ITEMS + "/" + result["items"][0]["id"]
    pizza = {"product_id": store.pizza, "modifier_ids": [store.small]}
    assert (await client.post(ITEMS, json=pizza)).json()["error"]["code"] == "CART_ITEMS_LIMIT"
    assert (await client.post(ITEMS, json=body)).json()["error"]["code"] == "CART_UNITS_LIMIT"
    assert (await client.patch(path, json={"quantity": 5})).status_code == 409
    await store.configure(max_cart_items=2)
    assert (await client.post(ITEMS, json=pizza)).status_code == 200
    await store.configure(max_cart_items=1, max_cart_units=1)
    reduced = (await client.patch(path, json={"quantity": 2})).json()
    assert reduced["total_units"] == 3 and not reduced["can_checkout"]
    assert "CART_ITEMS_LIMIT" in reduced["issues"]
    assert "CART_UNITS_LIMIT" in reduced["issues"]
    assert (await client.delete(path)).json()["total_units"] == 1


async def test_catalog_changes(client: AsyncClient, store: Store) -> None:
    await store.configure(accepting_orders=True)
    body = {"product_id": store.pizza, "quantity": 2, "modifier_ids": [store.small, store.cheese]}
    result = (await client.post(ITEMS, json=body)).json()
    path = ITEMS + "/" + result["items"][0]["id"]
    await client.post(ITEMS, json={"product_id": store.dessert})
    db = store.session
    product = update(Product).where(Product.id == UUID(store.pizza))
    extra = update(Modifier).where(Modifier.id == UUID(store.cheese))
    await db.execute(product.values(price=500))
    await db.execute(extra.values(price_delta=100))
    await db.commit()
    result = (await client.get(CART)).json()
    assert result["subtotal"] == "1520" and result["items"][0]["previous_unit_total"] == "540"
    await db.execute(extra.values(is_available=False))
    await db.commit()
    result = (await client.get(CART)).json()
    assert result["subtotal"] == "320" and not result["can_checkout"]
    assert result["items"][0]["item_total"] == "1200"
    assert "MODIFIER_NOT_AVAILABLE" in result["items"][0]["issues"]
    assert (await client.post(ITEMS, json=body)).status_code == 422
    assert (await client.patch(path, json={"quantity": 1})).status_code == 200
    await db.execute(extra.values(is_available=True))
    await db.execute(product.values(is_available=False))
    await db.commit()
    assert (await client.post(ITEMS, json=body)).status_code == 409
    assert (await client.get(CART)).json()["subtotal"] == "320"
    await db.execute(product.values(is_available=True, is_active=False))
    await db.commit()
    assert "PRODUCT_INACTIVE" in (await client.get(CART)).json()["items"][0]["issues"]
    await db.execute(product.values(is_active=True))
    group = update(ModifierGroup).where(ModifierGroup.id == store.group)
    await db.execute(group.values(min_selections=2))
    await db.commit()
    assert "INVALID_MODIFIERS" in (await client.get(CART)).json()["items"][0]["issues"]
    await db.execute(group.values(min_selections=0))
    await db.execute(
        delete(ProductModifierGroup).where(
            ProductModifierGroup.product_id == UUID(store.pizza),
            ProductModifierGroup.modifier_group_id == store.group,
        )
    )
    await db.commit()
    assert (await client.get(CART)).json()["subtotal"] == "320"
    await db.execute(update(Category).where(Category.id == store.root).values(is_active=False))
    await db.commit()
    assert "CATEGORY_INACTIVE" in (await client.get(CART)).json()["items"][0]["issues"]
    assert (await client.delete(path)).json()["total_items"] == 1


async def test_concurrent_add(client: AsyncClient, store: Store) -> None:
    await store.configure(max_cart_units=3)
    body = {"product_id": store.pizza, "modifier_ids": [store.cheese, store.small]}
    responses = await asyncio.gather(*(client.post(ITEMS, json=body) for _ in range(5)))
    assert sorted(response.status_code for response in responses) == [200, 200, 200, 409, 409]
    result = (await client.get(CART)).json()
    assert result["total_items"] == 1 and result["total_units"] == 3
    query = select(func.count()).select_from(Cart).where(Cart.restaurant_id == store.rid)
    assert await store.session.scalar(query) == 1


async def test_database_guards(client: AsyncClient, store: Store) -> None:
    body = {"product_id": store.pizza, "modifier_ids": [store.small]}
    cart = (await client.post(ITEMS, json=body)).json()
    item_id = UUID(cart["items"][0]["id"])
    db = store.session
    for statement in [
        update(CartItem).where(CartItem.id == item_id).values(restaurant_id=store.other),
        update(CartItem).where(CartItem.id == item_id).values(quantity=0),
    ]:
        with pytest.raises(IntegrityError):
            async with db.begin_nested():
                await db.execute(statement)
    with pytest.raises(IntegrityError):
        async with db.begin_nested():
            db.add(
                CartItemModifier(
                    restaurant_id=store.rid, cart_item_id=item_id, modifier_id=UUID(store.small)
                )
            )
            await db.flush()


async def test_parallel_merge_and_clear(client: AsyncClient, store: Store) -> None:
    small = {"product_id": store.pizza, "modifier_ids": [store.small]}
    large = {"product_id": store.pizza, "modifier_ids": [store.large]}
    result = (await client.post(ITEMS, json=small)).json()
    path = ITEMS + "/" + result["items"][0]["id"]
    await client.post(ITEMS, json=large)
    responses = await asyncio.gather(
        client.patch(path, json={"modifier_ids": [store.large]}),
        client.post(ITEMS, json=large),
    )
    assert all(response.status_code == 200 for response in responses)
    result = (await client.get(CART)).json()
    assert result["total_items"] == 1 and result["total_units"] == 3
    path = ITEMS + "/" + result["items"][0]["id"]
    removed, cleared = await asyncio.gather(client.delete(path), client.delete(CART))
    assert removed.status_code in {200, 404} and cleared.status_code == 200
    assert (await client.get(CART)).json()["items"] == []
