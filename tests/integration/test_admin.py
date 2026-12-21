import asyncio
from datetime import datetime, timedelta
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.modules.admin import repository as admin_repo
from app.modules.auth.service import verify_token
from app.modules.catalog.models import Category, ModifierGroup, Product
from app.modules.restaurants import repository as restaurant_repo
from app.modules.restaurants import service as restaurant_service
from app.modules.users.models import Role, User

from .conftest import Store
from .test_orders import API, CART, add, preview, request, submit

pytestmark = pytest.mark.integration
ADMIN = "/api/v1/admin"
ORDERS = ADMIN + "/orders"
SETTINGS = ADMIN + "/settings"
CATEGORIES = ADMIN + "/categories"
PRODUCTS = ADMIN + "/products"
GROUPS = ADMIN + "/modifier-groups"
MODS = ADMIN + "/modifiers"


async def create_order(client: AsyncClient, store: Store, mode: str = "DELIVERY") -> dict:
    await store.configure(accepting_orders=True)
    await add(client, store)
    result = await submit(client, request(await preview(client, mode)), str(uuid4()))
    assert result.status_code == 201
    return result.json()


async def test_anonymous(client: AsyncClient) -> None:
    for path in [ORDERS, SETTINGS, CATEGORIES, PRODUCTS, GROUPS, MODS, ADMIN + "/restaurant"]:
        assert (await client.get(path)).status_code == 401
    assert (await client.get(ORDERS, headers={"Authorization": "Bearer bad"})).status_code == 401


async def test_permissions(
    client: AsyncClient, store: Store, settings: Settings, staff: dict[str, str]
) -> None:
    assert (await client.get(SETTINGS)).status_code == 401
    assert (await client.patch(SETTINGS, json={"accepting_orders": True})).status_code == 401
    assert (await client.get(SETTINGS, headers=store.second)).status_code == 401
    assert (await client.get(SETTINGS, headers=staff)).status_code == 200
    actor = verify_token(store.second["Authorization"].split()[1], settings)
    change = update(User).where(User.id == actor)
    await store.session.execute(change.values(role=Role.CUSTOMER))
    await store.session.commit()
    assert (await client.get(SETTINGS, headers=staff)).status_code == 403
    await store.session.execute(change.values(role=Role.ADMIN, is_active=False))
    await store.session.commit()
    assert (await client.get(SETTINGS, headers=staff)).status_code == 403


async def test_scope(client: AsyncClient, store: Store, staff: dict[str, str]) -> None:
    order = await create_order(client, store)
    client.headers.update(staff)
    other = Category(restaurant_id=store.other, name="Other")
    store.session.add(other)
    await store.session.flush()
    group = ModifierGroup(
        restaurant_id=store.other, name="Other", min_selections=0, max_selections=1
    )
    product = Product(restaurant_id=store.other, category_id=other.id, name="Foreign", price=10)
    store.session.add_all([group, product])
    await store.session.commit()
    assert (await client.get(f"{PRODUCTS}/{product.id}")).status_code == 404
    assert (await client.get(f"{SETTINGS}?restaurant_id={store.other}")).status_code == 422
    result = await client.patch(f"{PRODUCTS}/{store.pizza}", json={"category_id": str(other.id)})
    assert result.status_code == 404
    links = f"{PRODUCTS}/{store.pizza}/modifier-groups"
    result = await client.put(links, json={"modifier_group_ids": [str(group.id)]})
    assert result.status_code == 404
    store.rid, store.other = store.other, store.rid
    assert (await client.get(ORDERS)).json()["total"] == 0
    path = f"{ORDERS}/{order['id']}"
    assert (await client.get(path)).status_code == 404
    assert (await client.get(path + "/history")).status_code == 404
    assert (await client.patch(path + "/status", json={"status": "CONFIRMED"})).status_code == 404


@pytest.mark.parametrize("mode", ["DELIVERY", "DINE_IN"])
async def test_admin_progress(
    client: AsyncClient, store: Store, staff: dict[str, str], mode: str
) -> None:
    order = await create_order(client, store, mode)
    path = f"{ORDERS}/{order['id']}"
    client.headers.update(staff)
    original = (await client.get(path)).json()
    assert original["allowed_transitions"] == ["CONFIRMED", "REJECTED"]
    assert original["items"] == order["items"]
    values = {"accepting_orders": False, "delivery_enabled": False, "dine_in_enabled": False}
    assert (await client.patch(SETTINGS, json=values)).status_code == 200
    for target in ["CANCELLED", "READY", "NEW"]:
        result = await client.patch(path + "/status", json={"status": target})
        assert result.status_code == 409
    steps = ["CONFIRMED", "PREPARING", "READY"]
    if mode == "DELIVERY":
        steps.append("OUT_FOR_DELIVERY")
    steps.append("COMPLETED")
    for step in steps:
        assert step in original["allowed_transitions"]
        response = await client.patch(path + "/status", json={"status": step})
        assert response.status_code == 200
        original = response.json()
        assert original["status"] == step
    assert original["allowed_transitions"] == []
    history = (await client.get(path + "/history")).json()["items"]
    assert [row["new_status"] for row in history] == ["NEW", *steps]
    assert all(row["actor_user_id"] and row["source"] == "ADMIN" for row in history[1:])
    public = await client.get(f"{API}/{order['id']}", headers=store.first)
    assert public.json()["status"] == "COMPLETED"


async def test_queue(client: AsyncClient, store: Store, staff: dict[str, str]) -> None:
    first = await create_order(client, store)
    client.headers.update(store.second)
    second = await create_order(client, store, "DINE_IN")
    client.headers.update(staff)
    path = f"{ORDERS}/{first['id']}/status"
    assert (await client.patch(path, json={"status": "REJECTED"})).status_code == 422
    reason = {"status": "REJECTED", "reason": "Closed"}
    assert (await client.patch(path, json=reason)).json()["rejection_reason"] == "Closed"
    page = (await client.get(ORDERS, params={"page_size": 1})).json()
    assert page["total"] == 2 and page["total_pages"] == 2
    assert page["items"][0]["id"] == second["id"]
    created = datetime.fromisoformat(first["created_at"])
    filters = {
        "status": "REJECTED",
        "fulfillment_type": "DELIVERY",
        "date_from": (created - timedelta(seconds=1)).isoformat(),
        "date_to": created.isoformat(),
        "order_number": first["order_number"],
    }
    result = (await client.get(ORDERS, params=filters)).json()
    assert result["total"] == 1 and result["items"][0]["customer_phone"] == first["customer_phone"]
    for field in ("status", "fulfillment_type", "order_number", "date_from"):
        param = second["created_at"] if field == "date_from" else second[field]
        assert (await client.get(ORDERS, params={field: param})).json()["total"] == 1
    assert (await client.get(ORDERS, params={"date_from": "2026-01-01"})).status_code == 422


async def test_category_tree(client: AsyncClient, store: Store, staff: dict[str, str]) -> None:
    client.headers.update(staff)
    root = f"{CATEGORIES}/{store.root}"
    category = (await client.post(CATEGORIES, json={"name": "Extra"})).json()
    child = f"{CATEGORIES}/{category['id']}"
    assert (await client.patch(child, json={"parent_id": str(store.root)})).status_code == 200
    assert (await client.patch(root, json={"parent_id": category["id"]})).status_code == 409
    assert (await client.patch(child, json={"parent_id": category["id"]})).status_code == 409
    await client.patch(child, json={"is_active": False})
    await client.patch(root, json={"is_active": False})
    hidden = await client.get(f"/api/v1/products/{store.pizza}")
    assert hidden.status_code == 404, hidden.text
    assert hidden.json()["error"]["code"] == "PRODUCT_NOT_FOUND"
    page = await client.get(PRODUCTS, params={"category_id": str(store.root)})
    assert page.json()["total"] == 4
    await client.patch(root, json={"is_active": True})
    assert (await client.get(f"/api/v1/products/{store.pizza}")).status_code == 200
    assert not (await client.get(child)).json()["is_active"]
    params = {"parent_id": str(store.root), "is_active": False}
    assert (await client.get(CATEGORIES, params=params)).json()[0]["id"] == category["id"]


async def test_cycle_race(client: AsyncClient, staff: dict[str, str]) -> None:
    client.headers.update(staff)
    a, b = [(await client.post(CATEGORIES, json={"name": n})).json()["id"] for n in ["A", "B"]]
    results = await asyncio.gather(
        client.patch(f"{CATEGORIES}/{a}", json={"parent_id": b}),
        client.patch(f"{CATEGORIES}/{b}", json={"parent_id": a}),
    )
    assert sorted(row.status_code for row in results) == [200, 409]


async def test_catalog_crud(client: AsyncClient, store: Store, staff: dict[str, str]) -> None:
    client.headers.update(staff)
    body = {"category_id": str(store.root), "name": "Hot Soup", "price": "250", "weight": 300}
    result = await client.post(PRODUCTS, json=body)
    assert result.status_code == 201
    pid = result.json()["id"]
    path = f"{PRODUCTS}/{pid}"
    assert (await client.patch(path, json={"price": "1.5"})).status_code == 422
    assert (await client.patch(path, json={"price": "310"})).json()["price"] == "310"
    await client.patch(path, json={"is_active": False, "is_available": False})
    filters = {"is_active": False, "is_available": False, "search": "sOuP"}
    page = (await client.get(PRODUCTS, params=filters)).json()
    assert page["total"] == 1 and page["items"][0]["id"] == pid
    hidden = await client.get(f"/api/v1/products/{pid}")
    assert hidden.status_code == 404, hidden.text
    assert hidden.json()["error"]["code"] == "PRODUCT_NOT_FOUND"
    await client.patch(path, json={"is_active": True, "is_available": True})
    group = {"name": "Extras", "min_selections": 0, "max_selections": 2}
    gid = (await client.post(GROUPS, json=group)).json()["id"]
    invalid = await client.patch(f"{GROUPS}/{gid}", json={"min_selections": 3, "name": "Bad"})
    assert invalid.status_code == 422
    assert (await client.get(f"{GROUPS}/{gid}")).json()["name"] == "Extras"
    mod = {"name": "Bread", "modifier_group_id": gid, "price_delta": "0"}
    mid = (await client.post(MODS, json=mod)).json()["id"]
    result = await client.patch(f"{MODS}/{mid}", json={"price_delta": "50"})
    assert result.json()["price_delta"] == "50"
    assert (await client.patch(f"{MODS}/{mid}", json={"modifier_group_id": gid})).status_code == 422
    assert len((await client.get(MODS, params={"modifier_group_id": gid})).json()) == 1
    links = path + "/modifier-groups"
    ids = [gid, str(store.group)]
    assert (await client.put(links, json={"modifier_group_ids": ids})).status_code == 200
    for invalid_ids, expected in [([gid, gid], 422), ([gid, str(uuid4())], 404)]:
        result = await client.put(links, json={"modifier_group_ids": invalid_ids})
        assert result.status_code == expected
        assert [row["id"] for row in (await client.get(links)).json()] == ids
    card = (await client.get(f"/api/v1/products/{pid}")).json()
    assert card["modifier_groups"][0]["modifiers"][0]["id"] == mid
    assert (await client.put(links, json={"modifier_group_ids": []})).json() == []
    assert (await client.get(f"{GROUPS}/{gid}")).status_code == 200


async def test_cart_and_snapshots(client: AsyncClient, store: Store, staff: dict[str, str]) -> None:
    order = await create_order(client, store)
    await add(client, store)
    quote = await preview(client)
    path = f"{PRODUCTS}/{store.pizza}"
    mod = f"{MODS}/{store.cheese}"
    group = f"{GROUPS}/{store.group}"

    async def patch(url: str, **fields: object) -> None:
        assert (await client.patch(url, headers=staff, json=fields)).status_code == 200

    await patch(SETTINGS, delivery_fee="250", cancellation_timeout_seconds=600)
    conflict = await submit(client, request(quote), "changed-fee")
    assert conflict.json()["error"]["code"] == "CART_PRICE_CHANGED"
    await patch(SETTINGS, minimum_delivery_order_amount="1500", max_cart_units=1)
    reasons = (await preview(client))["issues"]
    assert "MINIMUM_ORDER_AMOUNT_NOT_REACHED" in reasons and "CART_UNITS_LIMIT" in reasons
    await patch(SETTINGS, minimum_delivery_order_amount="1000", max_cart_units=100)
    await patch(path, price="500", name="New pizza")
    await patch(mod, price_delta="100")
    assert (await client.get(CART)).json()["subtotal"] == "1200"
    for url in (path, mod):
        await patch(url, is_available=False)
        cart = (await client.get(CART)).json()
        assert cart["total_items"] == 1 and cart["subtotal"] == "0" and not cart["can_checkout"]
        rejected = await submit(client, request(quote), "stop")
        assert rejected.status_code == 409
        await patch(url, is_available=True)
    await patch(group, min_selections=2)
    assert not (await preview(client))["can_checkout"]
    await patch(group, min_selections=0)
    await patch(group, is_active=False)
    assert not (await preview(client))["can_checkout"]
    await patch(group, is_active=True)
    assert (await preview(client))["can_checkout"]
    links = path + "/modifier-groups"
    await client.put(links, headers=staff, json={"modifier_group_ids": []})
    assert not (await preview(client))["can_checkout"]
    original = (await client.get(f"{API}/{order['id']}")).json()
    assert original["items"] == order["items"] and original["total"] == order["total"]
    assert original["cancellation_deadline_at"] == order["cancellation_deadline_at"]


async def test_restaurant(client: AsyncClient, store: Store, staff: dict[str, str]) -> None:
    client.headers.update(staff)
    path = ADMIN + "/restaurant"
    values = {"phone": "+1 202 555 0123", "latitude": 55, "longitude": 37, "name": "Bistro"}
    assert (await client.patch(path, json=values)).json()["phone"] == values["phone"]
    assert (await client.patch(path, json={"latitude": None})).status_code == 422
    assert (await client.get(path)).json()["latitude"] == "55"
    assert (await client.patch(path, json={"currency": "USD"})).status_code == 422
    assert (await client.patch(SETTINGS, json={"max_cart_items": 2})).status_code == 200
    public = await client.get("/api/v1/restaurant")
    assert public.status_code == 200, public.text
    assert public.json()["id"] == str(store.rid)
    settings = public.json()["settings"]
    assert settings["max_cart_items"] == 2 and settings["max_cart_units"] == 100


@pytest.mark.parametrize("operation", ["price", "stop", "fee", "disable", "groups", "rules"])
async def test_checkout_race(
    client: AsyncClient, store: Store, staff: dict[str, str], operation: str
) -> None:
    await store.configure(accepting_orders=True)
    await add(client, store)
    body = request(await preview(client))
    product = f"{PRODUCTS}/{store.pizza}"
    actions = {
        "price": (product, {"price": "600"}),
        "stop": (product, {"is_available": False}),
        "fee": (SETTINGS, {"delivery_fee": "300"}),
        "disable": (SETTINGS, {"accepting_orders": False}),
        "groups": (product + "/modifier-groups", {"modifier_group_ids": []}),
        "rules": (f"{GROUPS}/{store.group}", {"min_selections": 2}),
    }
    path, fields = actions[operation]
    method = "PUT" if operation == "groups" else "PATCH"
    order, changed = await asyncio.gather(
        submit(client, body),
        client.request(method, path, headers=staff, json=fields),
    )
    assert changed.status_code == 200
    assert order.status_code in {201, 409}
    cart = (await client.get(CART)).json()
    if order.status_code == 201:
        assert order.json()["total"] == "1280" and cart["total_units"] == 0
    else:
        assert cart["total_units"] == 2 and (await client.get(API)).json()["total"] == 0


async def test_transition_race(client: AsyncClient, store: Store, staff: dict[str, str]) -> None:
    order = await create_order(client, store)
    path = f"{ORDERS}/{order['id']}"
    client.headers.update(staff)
    results = await asyncio.gather(
        *(client.patch(path + "/status", json={"status": "CONFIRMED"}) for _ in range(2))
    )
    assert sorted(result.status_code for result in results) == [200, 409]
    assert len((await client.get(path + "/history")).json()["items"]) == 2


async def test_assignment_rollback(
    client: AsyncClient, store: Store, staff: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    client.headers.update(staff)
    url = f"{PRODUCTS}/{store.pizza}/modifier-groups"
    before = (await client.get(url)).json()
    assert len(before) == 2
    original = admin_repo.replace_groups

    async def fail(
        session: AsyncSession, rid: UUID, product_id: UUID, ids: list[UUID]
    ) -> list[ModifierGroup]:
        await original(session, rid, product_id, ids)
        raise RuntimeError("Simulated failure after flush")

    with monkeypatch.context() as patch:
        patch.setattr(admin_repo, "replace_groups", fail)
        assert (await client.put(url, json={"modifier_group_ids": []})).status_code == 500
    assert (await client.get(url)).json() == before


async def test_new_settings(client: AsyncClient, store: Store, staff: dict[str, str]) -> None:
    change = {
        "accepting_orders": True,
        "max_cart_items": 1,
        "delivery_fee": "250",
        "minimum_delivery_order_amount": "1200",
        "cancellation_timeout_seconds": 600,
    }
    assert (await client.patch(SETTINGS, headers=staff, json=change)).status_code == 200
    await add(client, store, 3)
    blocked = await client.post(CART + "/items", json={"product_id": store.dessert})
    assert blocked.json()["error"]["code"] == "CART_ITEMS_LIMIT"
    quote = await preview(client)
    assert quote["delivery_fee"] == "250" and quote["total"] == "1870"
    order = (await submit(client, request(quote))).json()
    deadline = datetime.fromisoformat(order["cancellation_deadline_at"])
    assert deadline - datetime.fromisoformat(order["created_at"]) == timedelta(seconds=600)


async def test_restaurant_scope(
    client: AsyncClient, store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    product = f"/api/v1/products/{store.pizza}"
    card = "/api/v1/restaurant"
    with monkeypatch.context() as patch:
        patch.setattr(restaurant_service, "find_restaurants", restaurant_repo.find_restaurants)
        for path in (card, product):
            response = await client.get(path)
            assert response.status_code == 503, response.text
            assert response.json() == {
                "error": {
                    "code": "RESTAURANT_UNAVAILABLE",
                    "message": "Ресторан не настроен",
                    "details": None,
                }
            }

    assert (await client.get(product)).status_code == 200
    store.rid, store.other = store.other, store.rid
    assert (await client.get(card)).json()["id"] == str(store.rid)
    unavailable = await client.get(product)
    assert unavailable.status_code == 404, unavailable.text
    assert unavailable.json()["error"]["code"] == "PRODUCT_NOT_FOUND"
