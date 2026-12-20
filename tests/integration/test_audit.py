import asyncio
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError

from app.core.config import Settings
from app.modules.cart.models import CartItem
from app.modules.catalog.models import Modifier, ModifierGroup, Product, ProductModifierGroup
from app.modules.restaurants.models import Restaurant, RestaurantSettings

from .conftest import Store
from .test_orders import API, CART, add, preview, request, submit

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def short_wait(settings: Settings) -> None:
    settings.db_lock_timeout_ms = 250


async def test_restaurant_lock(client: AsyncClient, store: Store) -> None:
    db = store.session
    extra = [UUID(int=uuid4().int >> 64) for _ in range(2)]
    for uid in extra:
        db.add(Restaurant(id=uid, name="Other", settings=RestaurantSettings()))
    await db.commit()
    try:
        await db.execute(select(Restaurant.id).where(Restaurant.id == store.rid).with_for_update())
        async with asyncio.timeout(3):
            response = await client.get(CART)
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "DATABASE_BUSY"
    finally:
        await db.rollback()
        target = RestaurantSettings.restaurant_id.in_(extra)
        await db.execute(delete(RestaurantSettings).where(target))
        await db.execute(delete(Restaurant).where(Restaurant.id.in_(extra)))
        await db.commit()
    assert (await client.get(CART)).status_code == 200


async def test_late_timeout_rolls_back_checkout(client: AsyncClient, store: Store) -> None:
    await store.configure(accepting_orders=True)
    cart = await add(client, store)
    payload = request(await preview(client))
    item_id = UUID(cart["items"][0]["id"])
    await store.session.execute(select(CartItem.id).where(CartItem.id == item_id).with_for_update())
    try:
        async with asyncio.timeout(3):
            response = await submit(client, payload)
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "DATABASE_BUSY"
    finally:
        await store.session.rollback()
    assert (await client.get(CART)).json() == cart
    assert (await client.get(API)).json()["total"] == 0
    assert (await client.get("/api/v1/users/me")).json()["phone"] is None
    assert (await submit(client, payload)).status_code == 201
    assert (await submit(client, payload)).status_code == 200


@pytest.mark.parametrize(
    ("column", "value"),
    [
        ("delivery_fee", 100_001),
        ("minimum_delivery_order_amount", 1_000_001),
        ("max_cart_items", 501),
        ("max_cart_units", 1001),
    ],
)
async def test_settings_checks(store: Store, column: str, value: int) -> None:
    with pytest.raises(IntegrityError):
        async with store.session.begin_nested():
            query = update(RestaurantSettings).where(RestaurantSettings.restaurant_id == store.rid)
            await store.session.execute(query.values({column: value}))


async def test_product_cap(store: Store) -> None:
    query = update(Product).where(Product.id == UUID(store.pizza))
    with pytest.raises(IntegrityError):
        async with store.session.begin_nested():
            await store.session.execute(query.values(price=1_000_001))


async def test_invalid_comment(client: AsyncClient, store: Store) -> None:
    await store.configure(accepting_orders=True)
    cart = await add(client, store)
    payload = request(await preview(client))
    payload["customer_comment"] = "bad\x00text"
    response = await submit(client, payload)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"
    assert (await client.get(CART)).json() == cart


async def test_maximum_checkout(client: AsyncClient, store: Store) -> None:
    db = store.session
    product_id = UUID(store.dessert)
    await db.execute(update(Product).where(Product.id == product_id).values(price=1_000_000))
    group_id = uuid4()
    db.add(
        ModifierGroup(
            id=group_id,
            restaurant_id=store.rid,
            name="Maximum",
            min_selections=0,
            max_selections=256,
        )
    )
    await db.flush()
    db.add(
        ProductModifierGroup(
            restaurant_id=store.rid, product_id=product_id, modifier_group_id=group_id
        )
    )
    ids = [uuid4() for _ in range(256)]
    db.add_all(
        Modifier(
            id=uid,
            restaurant_id=store.rid,
            modifier_group_id=group_id,
            name="Option",
            price_delta=Decimal(1_000_000),
        )
        for uid in ids
    )
    await store.configure(
        accepting_orders=True, max_cart_items=500, max_cart_units=1000, delivery_fee=100_000
    )
    response = await client.post(
        CART + "/items",
        json={"product_id": store.dessert, "quantity": 1000, "modifier_ids": list(map(str, ids))},
    )
    assert response.status_code == 200
    assert response.json()["subtotal"] == "257000000000"
    quote = await preview(client)
    assert quote["total"] == "257000100000"
    order = await submit(client, request(quote))
    assert order.status_code == 201
    assert order.json()["total"] == quote["total"]
    assert len(order.json()["items"][0]["modifiers"]) == 256
