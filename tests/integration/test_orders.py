import asyncio
from datetime import datetime, timedelta
from uuid import UUID

import pytest
from httpx import AsyncClient, Response
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.cart import repository as carts
from app.modules.cart.models import Cart
from app.modules.catalog.models import Modifier, ModifierGroup, Product
from app.modules.orders.models import Order, OrderStatusHistory

from .conftest import Store

pytestmark = pytest.mark.integration
API = "/api/v1/orders"
CART = "/api/v1/cart"
PHONE = "+12025550123"


async def add(client: AsyncClient, store: Store, quantity: int = 2) -> dict:
    response = await client.post(
        CART + "/items",
        json={
            "product_id": store.pizza,
            "quantity": quantity,
            "modifier_ids": [store.small, store.cheese],
        },
    )
    assert response.status_code == 200
    return response.json()


async def preview(client: AsyncClient, mode: str = "DELIVERY") -> dict:
    response = await client.post(API + "/preview", json={"fulfillment_type": mode})
    assert response.status_code == 200
    return response.json()


def request(quote: dict) -> dict:
    body = {
        "customer_phone": PHONE,
        "cart_version": quote["cart_version"],
        "fulfillment_type": quote["fulfillment_type"],
        "expected_subtotal": quote["subtotal"],
        "expected_delivery_fee": quote["delivery_fee"],
        "expected_total": quote["total"],
    }
    if quote["fulfillment_type"] == "DELIVERY":
        body.update(delivery_address="Test", delivery_latitude=55.5, delivery_longitude=37.5)
    return body


async def submit(client: AsyncClient, body: dict, key: str = "checkout") -> Response:
    return await client.post(API, json=body, headers={"Idempotency-Key": key})


async def test_delivery(client: AsyncClient, store: Store) -> None:
    await store.configure(accepting_orders=True)
    cart = await add(client, store)
    quote = await preview(client)
    assert quote["can_checkout"] and quote["subtotal"] == "1080"
    assert quote["delivery_fee"] == "200" and quote["total"] == "1280"
    assert (await client.get(CART)).json() == cart
    body = request(quote)
    assert (await client.post(API, json=body)).status_code == 422
    response = await submit(client, body)
    assert response.status_code == 201
    order = response.json()
    assert order["status"] == "NEW" and order["order_number"] > 0
    assert order["total"] == "1280" and order["customer_name"].startswith("Test")
    line = order["items"][0]
    assert line["quantity"] == 2 and line["unit_total"] == "540"
    assert line["item_total"] == "1080" and line["modifiers_total"] == "90"
    assert {m["modifier_group_name"] for m in line["modifiers"]} == {
        "Размер пиццы",
        "Дополнительные ингредиенты",
    }
    created = datetime.fromisoformat(order["created_at"])
    deadline = datetime.fromisoformat(order["cancellation_deadline_at"])
    assert deadline - created == timedelta(seconds=300)
    empty = (await client.get(CART)).json()
    assert not empty["items"] and empty["version"] == cart["version"] + 1
    assert (await client.get("/api/v1/users/me")).json()["phone"] == PHONE
    history = select(OrderStatusHistory).where(OrderStatusHistory.order_id == UUID(order["id"]))
    entry = (await store.session.scalars(history)).one()
    assert entry.previous_status is None and entry.new_status == "NEW"
    path = API + "/" + order["id"]
    assert (await client.get(path, headers=store.second)).status_code == 404
    store.rid, store.other = store.other, store.rid
    assert (await client.get(path)).status_code == 404
    store.rid, store.other = store.other, store.rid
    await store.session.execute(
        update(Product)
        .where(Product.id == UUID(store.pizza))
        .values(price=10, name="New", is_active=False)
    )
    await store.session.execute(
        update(Modifier)
        .where(Modifier.id == UUID(store.cheese))
        .values(name="New", price_delta=10, is_active=False)
    )
    await store.session.execute(
        update(ModifierGroup).where(ModifierGroup.id == store.group).values(name="New")
    )
    await store.configure(accepting_orders=False, delivery_fee=900, cancellation_timeout_seconds=0)
    await client.patch("/api/v1/users/me", json={"phone": "+12025550124"})
    assert (await client.get(path)).json() == order
    repeat = await submit(client, body)
    assert repeat.status_code == 200 and repeat.json() == order
    conflict = await submit(client, body | {"customer_comment": "different"})
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"


async def test_conditions(client: AsyncClient, store: Store) -> None:
    empty = await preview(client)
    assert not empty["can_checkout"] and "CART_EMPTY" in empty["issues"]
    assert (await submit(client, request(empty))).status_code == 409
    await add(client, store, 1)
    body = request(await preview(client, "DINE_IN"))
    response = await submit(client, body)
    assert response.json()["error"]["code"] == "RESTAURANT_NOT_ACCEPTING_ORDERS"
    await store.configure(accepting_orders=True, dine_in_enabled=False)
    assert (await submit(client, body)).status_code == 409
    delivery = request(await preview(client))
    result = await submit(client, delivery)
    assert result.json()["error"]["code"] == "MINIMUM_ORDER_AMOUNT_NOT_REACHED"
    await store.configure(dine_in_enabled=True, delivery_enabled=False)
    result = await submit(client, delivery)
    assert result.json()["error"]["code"] == "DELIVERY_NOT_AVAILABLE"
    result = await submit(client, body | {"table_number": "7"})
    assert result.status_code == 201
    assert result.json()["delivery_fee"] == "0" and result.json()["total"] == "540"


@pytest.mark.parametrize("change", ["product", "modifier", "fee", "version"])
async def test_changed(client: AsyncClient, store: Store, change: str) -> None:
    await store.configure(accepting_orders=True)
    cart = await add(client, store)
    body = request(await preview(client))
    if change == "product":
        await store.session.execute(
            update(Product).where(Product.id == UUID(store.pizza)).values(price=600)
        )
    elif change == "modifier":
        await store.session.execute(
            update(Modifier).where(Modifier.id == UUID(store.cheese)).values(price_delta=100)
        )
    elif change == "fee":
        await store.configure(delivery_fee=300)
    else:
        body["cart_version"] -= 1
    await store.session.commit()
    response = await submit(client, body)
    assert response.status_code == 409
    error = response.json()["error"]
    assert error["code"] == ("CART_CHANGED" if change == "version" else "CART_PRICE_CHANGED")
    assert error["details"]["preview"] == await preview(client)
    assert (await client.get(CART)).json()["version"] == cart["version"]
    assert (await submit(client, request(await preview(client)))).status_code == 201


@pytest.mark.parametrize("change", ["product", "modifier", "group", "limit"])
async def test_invalid_cart(client: AsyncClient, store: Store, change: str) -> None:
    await store.configure(accepting_orders=True)
    await add(client, store)
    body = request(await preview(client))
    if change == "limit":
        await store.configure(max_cart_units=1)
    else:
        changes = {
            "product": update(Product)
            .where(Product.id == UUID(store.pizza))
            .values(is_available=False),
            "modifier": update(Modifier)
            .where(Modifier.id == UUID(store.cheese))
            .values(is_active=False),
            "group": update(ModifierGroup)
            .where(ModifierGroup.id == store.group)
            .values(min_selections=2),
        }
        await store.session.execute(changes[change])
        await store.session.commit()
    assert not (await preview(client))["can_checkout"]
    assert (await submit(client, body)).status_code == 409
    assert (await client.get(CART)).json()["total_units"] == 2


@pytest.mark.parametrize("same", [True, False])
async def test_parallel(client: AsyncClient, store: Store, same: bool) -> None:
    await store.configure(accepting_orders=True)
    await add(client, store)
    body = request(await preview(client))
    first, second = await asyncio.gather(
        submit(client, body, "a"), submit(client, body, "a" if same else "b")
    )
    assert sorted([first.status_code, second.status_code]) == ([200, 201] if same else [201, 409])
    if same:
        assert first.json() == second.json()
    query = select(func.count()).select_from(Order).where(Order.restaurant_id == store.rid)
    assert await store.session.scalar(query) == 1
    client.headers.update(store.second)
    await add(client, store)
    other = await submit(client, body, "a")
    assert other.status_code == 201
    numbers = select(Order.order_number).where(Order.restaurant_id == store.rid)
    assert len(set(await store.session.scalars(numbers))) == 2


async def test_concurrent_edit(client: AsyncClient, store: Store) -> None:
    await store.configure(accepting_orders=True)
    cart = await add(client, store)
    body = request(await preview(client))
    purchase, edit = await asyncio.gather(
        submit(client, body),
        client.patch(CART + "/items/" + cart["items"][0]["id"], json={"quantity": 3}),
    )
    assert (purchase.status_code, edit.status_code) in {(201, 404), (409, 200)}
    remaining = (await client.get(CART)).json()["total_units"]
    assert remaining == (0 if purchase.status_code == 201 else 3)


async def test_rollback(client: AsyncClient, store: Store, monkeypatch: pytest.MonkeyPatch) -> None:
    await store.configure(accepting_orders=True)
    initial = await add(client, store)
    body = request(await preview(client))
    clear = carts.clear

    async def fail(session: AsyncSession, cart: Cart) -> None:
        await clear(session, cart)
        raise RuntimeError("Simulated rollback")

    with monkeypatch.context() as patch:
        patch.setattr(carts, "clear", fail)
        assert (await submit(client, body)).status_code == 500
    assert (await client.get(CART)).json() == initial
    query = select(Order.id).where(Order.restaurant_id == store.rid)
    assert await store.session.scalar(query) is None
    assert (await submit(client, body)).status_code == 201


async def test_competing_payloads_and_replay_with_new_cart(
    client: AsyncClient, store: Store
) -> None:
    await store.configure(accepting_orders=True)
    await add(client, store)
    body = request(await preview(client))
    payloads = [body | {"customer_comment": comment} for comment in ("first", "second")]
    results = await asyncio.gather(*(submit(client, data) for data in payloads))
    assert sorted(result.status_code for result in results) == [201, 409]
    winner = next(i for i, result in enumerate(results) if result.status_code == 201)
    order = results[winner].json()
    assert order["customer_comment"] == payloads[winner]["customer_comment"]
    assert results[1 - winner].json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"

    new_cart = await add(client, store, quantity=3)
    repeat = await submit(client, payloads[winner])
    assert repeat.status_code == 200 and repeat.json() == order
    conflict = await submit(client, payloads[1 - winner])
    assert conflict.status_code == 409
    assert (await client.get(CART)).json() == new_cart
    query = select(func.count()).select_from(Order).where(Order.restaurant_id == store.rid)
    assert await store.session.scalar(query) == 1
    history = select(OrderStatusHistory).where(OrderStatusHistory.order_id == UUID(order["id"]))
    assert (await store.session.scalars(history)).one().new_status == "NEW"
