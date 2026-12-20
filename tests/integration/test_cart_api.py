import asyncio
from uuid import UUID

import pytest
from httpx import AsyncClient
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.cart import repository as carts
from app.modules.cart.models import Cart, CartItem, CartItemModifier
from app.modules.catalog.models import (
    Category,
    Modifier,
    ModifierGroup,
    Product,
    ProductModifierGroup,
)

from .conftest import Store

pytestmark = pytest.mark.integration
CART = "/api/v1/cart"
ITEMS = CART + "/items"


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


async def test_selection_rollback(
    client: AsyncClient, store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    body = {"product_id": store.pizza, "modifier_ids": [store.small]}
    original = (await client.post(ITEMS, json=body)).json()
    path = ITEMS + "/" + original["items"][0]["id"]
    replace = carts.replace_selection

    async def fail(session: AsyncSession, item: CartItem, ids: list[UUID]) -> None:
        await replace(session, item, ids)
        await session.flush()
        raise RuntimeError("Simulated failure after replacing modifiers")

    changes = {"quantity": 2, "modifier_ids": [store.large]}
    with monkeypatch.context() as patch:
        patch.setattr(carts, "replace_selection", fail)
        assert (await client.patch(path, json=changes)).status_code == 500
    assert (await client.get(CART)).json() == original
    updated = await client.patch(path, json=changes)
    assert updated.status_code == 200
    assert updated.json()["version"] == original["version"] + 1
    assert updated.json()["total_units"] == 2


async def test_competing_configurations_at_item_limit(client: AsyncClient, store: Store) -> None:
    await store.configure(max_cart_items=1)
    results = await asyncio.gather(
        client.post(ITEMS, json={"product_id": store.pizza, "modifier_ids": [store.small]}),
        client.post(ITEMS, json={"product_id": store.pizza, "modifier_ids": [store.large]}),
    )
    accepted, refused = sorted(results, key=lambda response: response.status_code)
    assert accepted.status_code == 200 and refused.status_code == 409
    assert refused.json()["error"]["code"] == "CART_ITEMS_LIMIT"
    assert (await client.get(CART)).json() == accepted.json()
