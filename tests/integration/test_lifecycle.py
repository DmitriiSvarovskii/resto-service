import asyncio
from datetime import datetime, timedelta
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError
from app.modules.auth.service import verify_token
from app.modules.catalog.models import Product
from app.modules.orders import lifecycle, repository, transitions
from app.modules.orders.models import Order, OrderStatusHistory, Status
from app.modules.users.models import Role, User

from .conftest import Store
from .test_orders import API, CART, add, preview, request, submit

pytestmark = pytest.mark.integration


async def purchase(client: AsyncClient, store: Store, mode: str = "DELIVERY") -> dict:
    await store.configure(accepting_orders=True)
    await add(client, store)
    result = await submit(client, request(await preview(client, mode)), str(uuid4()))
    assert result.status_code == 201
    return result.json()


@pytest.fixture
async def admin(store: Store, settings: Settings) -> UUID:
    actor = verify_token(store.second["Authorization"].split()[1], settings)
    await store.session.execute(update(User).where(User.id == actor).values(role=Role.ADMIN))
    await store.session.commit()
    return actor


async def move(store: Store, actor: UUID, oid: UUID, status: Status, note: str = "") -> int:
    async with AsyncSession(store.session.bind) as session:
        try:
            async with session.begin():
                await lifecycle.change_status(session, actor, oid, status, admin=True, comment=note)
        except AppError as error:
            return error.status
    return 200


async def events(client: AsyncClient, oid: UUID) -> list[dict]:
    return (await client.get(f"{API}/{oid}/history")).json()["items"]


@pytest.mark.parametrize("mode", ["DELIVERY", "DINE_IN"])
async def test_progress(client: AsyncClient, store: Store, admin: UUID, mode: str) -> None:
    order = await purchase(client, store, mode)
    oid = UUID(order["id"])
    path = [Status.CONFIRMED, Status.PREPARING, Status.READY]
    if mode == "DELIVERY":
        path.append(Status.OUT_FOR_DELIVERY)
    path.append(Status.COMPLETED)
    assert await move(store, admin, oid, Status.READY) == 409
    for target in path:
        assert await move(store, admin, oid, target, "private") == 200
        if target in (Status.PREPARING, Status.READY):
            response = await client.post(f"{API}/{oid}/cancel")
            assert response.json()["error"]["code"] == "ORDER_CANCELLATION_NOT_ALLOWED"
    assert await move(store, admin, oid, Status.COMPLETED) == 409
    rows = await events(client, oid)
    assert [row["new_status"] for row in rows] == [Status.NEW, *path]
    assert [row["previous_status"] for row in rows] == [None, Status.NEW, *path[:-1]]
    assert rows[0]["source"] == "SYSTEM"
    assert all(row["source"] == "ADMIN" for row in rows[1:])
    assert all(row["comment"] is None and "actor_user_id" not in row for row in rows)
    times = [datetime.fromisoformat(row["created_at"]) for row in rows]
    assert times == sorted(times)
    query = select(OrderStatusHistory).where(
        OrderStatusHistory.order_id == oid, OrderStatusHistory.source == "ADMIN"
    )
    records = (await store.session.scalars(query)).all()
    assert len(records) == len(path)
    assert all(row.actor_user_id == admin and row.comment == "private" for row in records)
    assert (await client.get(API)).json()["items"][0]["status"] == "COMPLETED"


@pytest.mark.parametrize("confirmed", [True, False])
async def test_cancel(client: AsyncClient, store: Store, admin: UUID, confirmed: bool) -> None:
    order = await purchase(client, store)
    oid = UUID(order["id"])
    if confirmed:
        assert await move(store, admin, oid, Status.CONFIRMED) == 200
    await store.configure(cancellation_timeout_seconds=0)
    cart = await add(client, store, 1)
    path = f"{API}/{oid}/cancel"
    result = await client.post(path, json={"reason": "Передумал"})
    assert result.status_code == 200
    data = result.json()
    assert data["status"] == "CANCELLED" and not data["can_cancel"]
    assert data["cancelled_at"] == data["updated_at"]
    assert data["cancellation_deadline_at"] == order["cancellation_deadline_at"]
    assert data["cancellation_reason"] == "Передумал" and data["items"] == order["items"]
    assert (await client.get(CART)).json() == cart
    assert (await client.post(path)).status_code == 409
    rows = await events(client, oid)
    assert len(rows) == 2 + int(confirmed)
    assert rows[-1]["source"] == "CUSTOMER" and rows[-1]["comment"] == "Передумал"
    entry = await store.session.scalar(
        select(OrderStatusHistory).where(
            OrderStatusHistory.order_id == oid, OrderStatusHistory.new_status == Status.CANCELLED
        )
    )
    assert entry.actor_user_id == (await store.session.get(Order, oid)).user_id


async def test_reject(client: AsyncClient, store: Store, admin: UUID) -> None:
    await store.configure(cancellation_timeout_seconds=0)
    oid = UUID((await purchase(client, store))["id"])
    assert await move(store, admin, oid, Status.REJECTED, " ") == 422
    assert await move(store, admin, oid, Status.REJECTED, "Sold out") == 200
    result = (await client.get(f"{API}/{oid}")).json()
    assert result["rejection_reason"] == "Sold out" and not result["can_cancel"]
    assert (await events(client, oid))[-1]["comment"] == "Sold out"


async def test_list_and_access(client: AsyncClient, store: Store, settings: Settings) -> None:
    empty = (await client.get(API)).json()
    assert empty == {"items": [], "total": 0, "total_pages": 0, "page": 1, "page_size": 20}
    assert (await client.get(API + "?page_size=101")).status_code == 422
    a = await purchase(client, store)
    b = await purchase(client, store, "DINE_IN")
    oid = UUID(a["id"])
    actor = verify_token(store.first["Authorization"].split()[1], settings)
    assert await move(store, actor, oid, Status.CONFIRMED) == 403
    assert (await client.post(f"{API}/{oid}/cancel", json={"status": "READY"})).status_code == 422
    assert (await client.post(f"{API}/{oid}/cancel")).status_code == 200
    await store.session.execute(
        update(Product).where(Product.id == UUID(store.pizza)).values(price=100)
    )
    await store.session.execute(
        update(Order)
        .where(Order.id == UUID(b["id"]))
        .values(created_at=datetime.fromisoformat(a["created_at"]))
    )
    await store.session.commit()
    pages = [(await client.get(f"{API}?page={n}&page_size=1")).json() for n in [1, 2]]
    assert [p["items"][0]["id"] for p in pages] == sorted([a["id"], b["id"]], reverse=True)
    assert pages[0]["total_pages"] == 2
    filtered = (await client.get(API + "?status=CANCELLED&fulfillment_type=DELIVERY")).json()
    assert filtered["total"] == 1
    row = filtered["items"][0]
    assert row["id"] == a["id"] and row["total"] == "1280"
    assert row["total_items"] == 1 and row["total_units"] == 2 and not row["can_cancel"]
    assert (await client.get(API + "?fulfillment_type=DINE_IN")).json()["total"] == 1
    assert (await client.get(API + "?status=NEW")).json()["total"] == 1
    for headers in [store.second, store.first]:
        if headers == store.first:
            store.rid, store.other = store.other, store.rid
        assert (await client.get(API, headers=headers)).json()["items"] == []
        for suffix in ["", "/history"]:
            assert (await client.get(f"{API}/{oid}{suffix}", headers=headers)).status_code == 404
        assert (await client.post(f"{API}/{oid}/cancel", headers=headers)).status_code == 404


async def test_anonymous_list(client: AsyncClient) -> None:
    assert (await client.get(API)).status_code == 401


async def test_parallel_cancel(client: AsyncClient, store: Store) -> None:
    oid = UUID((await purchase(client, store))["id"])
    results = await asyncio.gather(*(client.post(f"{API}/{oid}/cancel") for _ in range(4)))
    assert sorted(result.status_code for result in results) == [200, 409, 409, 409]
    assert len(await events(client, oid)) == 2


async def test_cancel_vs_preparing(client: AsyncClient, store: Store, admin: UUID) -> None:
    oid = UUID((await purchase(client, store))["id"])
    assert await move(store, admin, oid, Status.CONFIRMED) == 200
    cancel, prepare = await asyncio.gather(
        client.post(f"{API}/{oid}/cancel"), move(store, admin, oid, Status.PREPARING)
    )
    assert sorted([cancel.status_code, prepare]) == [200, 409]
    rows = await events(client, oid)
    assert len(rows) == 3
    assert rows[-1]["new_status"] == ("CANCELLED" if cancel.status_code == 200 else "PREPARING")


@pytest.mark.parametrize("reject", [True, False])
async def test_concurrent_confirmation(
    client: AsyncClient, store: Store, admin: UUID, reject: bool
) -> None:
    oid = UUID((await purchase(client, store))["id"])
    first, second = await asyncio.gather(
        move(store, admin, oid, Status.CONFIRMED),
        move(store, admin, oid, Status.REJECTED if reject else Status.CONFIRMED, "reason"),
    )
    rows = await events(client, oid)
    assert first in (200, 409)
    if reject:
        assert second == 200 and rows[-1]["new_status"] == "REJECTED"
    else:
        assert sorted([first, second]) == [200, 409]
    assert len(rows) == len({row["new_status"] for row in rows})
    assert len(rows) == 1 + [first, second].count(200)


async def test_clock_after_lock(
    client: AsyncClient, store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    order = await purchase(client, store)
    oid = UUID(order["id"])
    deadline = datetime.fromisoformat(order["cancellation_deadline_at"])
    clock = deadline - timedelta(microseconds=1)
    monkeypatch.setattr(transitions, "now_utc", lambda: clock)
    assert (await client.get(f"{API}/{oid}")).json()["can_cancel"]
    assert (await client.get(API)).json()["items"][0]["can_cancel"]
    db = store.session
    await db.execute(select(Order.id).where(Order.id == oid).with_for_update())
    pending = asyncio.create_task(client.post(f"{API}/{oid}/cancel"))
    try:
        async with asyncio.timeout(5):
            while not await db.scalar(
                text(
                    "SELECT EXISTS (SELECT 1 FROM pg_stat_activity "
                    "WHERE pg_backend_pid() = ANY(pg_blocking_pids(pid)))"
                )
            ):
                await db.execute(text("SELECT pg_stat_clear_snapshot()"))
                await asyncio.sleep(0.01)
        clock = deadline
    finally:
        await db.rollback()
        response = await pending
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "ORDER_CANCELLATION_EXPIRED"
    clock += timedelta(seconds=1)
    assert not (await client.get(f"{API}/{oid}")).json()["can_cancel"]
    assert not (await client.get(API)).json()["items"][0]["can_cancel"]
    assert (await client.post(f"{API}/{oid}/cancel")).status_code == 409
    assert len(await events(client, oid)) == 1


async def test_atomic_history(
    client: AsyncClient, store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    oid = UUID((await purchase(client, store))["id"])

    async def fail(*args: object, **kwargs: object) -> None:
        raise RuntimeError("Failure after flush")

    with monkeypatch.context() as patch:
        patch.setattr(repository, "find", fail)
        assert (await client.post(f"{API}/{oid}/cancel")).status_code == 500
    assert (await client.get(f"{API}/{oid}")).json()["status"] == "NEW"
    assert len(await events(client, oid)) == 1


async def test_last_instant_and_confirmation(
    client: AsyncClient, store: Store, admin: UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    order = await purchase(client, store)
    oid = UUID(order["id"])
    deadline = datetime.fromisoformat(order["cancellation_deadline_at"])
    last = deadline - timedelta(microseconds=1)
    with monkeypatch.context() as patch:
        patch.setattr(transitions, "now_utc", lambda: last)
        response = await client.post(f"{API}/{oid}/cancel")
    assert response.status_code == 200
    assert datetime.fromisoformat(response.json()["cancelled_at"]) == last
    oid = UUID((await purchase(client, store))["id"])
    cancel, confirm = await asyncio.gather(
        client.post(f"{API}/{oid}/cancel"), move(store, admin, oid, Status.CONFIRMED)
    )
    assert cancel.status_code == 200 and confirm in (200, 409)
    rows = await events(client, oid)
    assert rows[-1]["new_status"] == "CANCELLED"
    assert len(rows) == (3 if confirm == 200 else 2)
