from datetime import UTC, datetime, timedelta
from decimal import Decimal
from importlib import import_module
from uuid import UUID, uuid4

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from httpx import AsyncClient
from sqlalchemy import Connection, event, select, text, update

from app.core.config import Settings
from app.modules.admin_auth.models import AdminSession
from app.modules.analytics import repository
from app.modules.auth.service import verify_token
from app.modules.catalog.models import Modifier, Product
from app.modules.orders.models import Order, OrderItem, OrderStatusHistory, Status
from app.modules.restaurants.models import Restaurant
from app.modules.users.models import Role, User

from .conftest import Store
from .test_admin import ADMIN, ORDERS, create_order

pytestmark = pytest.mark.integration
PERIOD = ADMIN + "/analytics/period"
LIVE = ADMIN + "/analytics/live"
CARD = ADMIN + "/restaurant"
DAY = PERIOD + "?period=custom&date_from=2025-01-02&date_to=2025-01-02"
START = datetime(2025, 1, 1, 21, tzinfo=UTC)


@pytest.mark.parametrize("change", ["disabled", "demoted", "revoked"])
async def test_access(
    client: AsyncClient, store: Store, staff: dict[str, str], settings: Settings, change: str
) -> None:
    uid = verify_token(store.second["Authorization"].split()[1], settings)
    for path in (PERIOD, LIVE):
        assert (await client.get(path, headers=store.second)).status_code == 401
    db = store.session
    if change == "revoked":
        await db.execute(
            update(AdminSession).where(AdminSession.user_id == uid).values(revoked_at=START)
        )
    else:
        fields = {"is_active": False} if change == "disabled" else {"role": Role.CUSTOMER}
        await db.execute(update(User).where(User.id == uid).values(**fields))
    await db.commit()
    for path in (PERIOD, LIVE):
        response = await client.get(path, headers=staff)
        assert response.status_code == (401 if change == "revoked" else 403)


async def test_calendar_api(client: AsyncClient, store: Store, staff: dict[str, str]) -> None:
    for path in (PERIOD, LIVE, ADMIN + "/timezones"):
        assert (await client.get(path)).status_code == 401
        result = await client.get(path + "?restaurant_id=" + str(store.other), headers=staff)
        assert result.status_code == 422
    client.headers.update(staff)
    assert "Europe/Moscow" in (await client.get(ADMIN + "/timezones")).json()
    assert (await client.get(CARD)).json()["timezone"] == "Europe/Moscow"
    assert (await client.patch(CARD, json={"timezone": "Moon/Base"})).status_code == 422
    assert (await client.get(PERIOD + "?period=custom")).status_code == 422
    assert (await client.get(PERIOD + "?period=tomorrow")).status_code == 422
    assert (await client.get(LIVE + "?period=today")).status_code == 422
    assert (await client.get(DAY.replace("2025-01-02", "1735776000"))).status_code == 422
    empty = (await client.get(DAY)).json()
    assert empty["summary"]["average_check"] is None
    assert not empty["top_products"] and len(empty["series"]) == 24
    assert all(point["completed_amount"] == "0" for point in empty["series"])
    assert (await client.get(LIVE)).json()["recent_orders"] == []
    await store.session.execute(
        update(Restaurant).where(Restaurant.id == store.rid).values(timezone="Invalid/Zone")
    )
    await store.session.commit()
    unavailable = await client.get(PERIOD)
    assert unavailable.status_code == 503
    assert unavailable.json()["error"]["code"] == "ANALYTICS_TIMEZONE_UNAVAILABLE"
    result = await client.patch(CARD, json={"timezone": "Asia/Tomsk"})
    assert result.json()["timezone"] == "Asia/Tomsk"
    assert datetime.fromisoformat((await client.get(DAY)).json()["period"]["start_at"]) == (
        START - timedelta(hours=4)
    )


async def test_concurrent_zone_change(
    client: AsyncClient, store: Store, staff: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    original = repository.period

    async def concurrent_commit(*args: object) -> dict | None:
        await store.session.execute(
            update(Restaurant).where(Restaurant.id == store.rid).values(timezone="Asia/Tomsk")
        )
        await store.session.commit()
        return await original(*args)

    with monkeypatch.context() as patch:
        patch.setattr(repository, "period", concurrent_commit)
        result = await client.get(DAY, headers=staff)
        assert result.status_code == 409
        assert result.json()["error"]["code"] == "ANALYTICS_CHANGED"
    assert (await client.get(DAY, headers=staff)).json()["timezone"] == "Asia/Tomsk"


async def test_snapshot(client: AsyncClient, store: Store, staff: dict[str, str]) -> None:
    placed = await create_order(client, store)
    client.headers.update(staff)
    path = f"{ORDERS}/{placed['id']}"
    for status in ("CONFIRMED", "PREPARING", "READY", "OUT_FOR_DELIVERY", "COMPLETED"):
        response = await client.patch(path + "/status", json={"status": status})
        assert response.status_code == 200, response.text
    db = store.session
    await db.execute(
        update(Product).where(Product.restaurant_id == store.rid).values(is_available=True)
    )
    await db.execute(
        update(Product)
        .where(Product.id == UUID(store.pizza))
        .values(name="Changed", price=1, is_active=False, is_available=False)
    )
    await db.execute(
        update(Modifier).where(Modifier.restaurant_id == store.rid).values(is_available=False)
    )
    await db.commit()
    data = (await client.get(PERIOD + "?period=last_7_days")).json()
    assert data["summary"]["completed_count"] == 1
    assert data["summary"]["completed_amount"] == placed["total"]
    assert data["summary"]["delivery_amount"] == placed["delivery_fee"]
    assert sum(int(row["amount"]) for row in data["top_products"]) == int(placed["subtotal"])
    pizza = next(row for row in data["top_products"] if row["product_id"] == store.pizza)
    assert pizza["snapshot_name"] != pizza["current_name"] == "Changed"
    assert pizza["is_active"] is False
    live = (await client.get(LIVE)).json()
    assert live["active_count"] == 0
    assert live["stop_list"]["products"]["count"] == 0
    mods = live["stop_list"]["modifiers"]
    assert mods["count"] >= 3 and len(mods["items"]) == 3
    assert set(live["recent_orders"][0]) == {
        "id",
        "status",
        "fulfillment_type",
        "order_number",
        "created_at",
        "total",
    }
    await client.patch(CARD, json={"timezone": "UTC"})
    detail = (await client.get(path)).json()
    for field in ("created_at", "cancellation_deadline_at"):
        assert detail[field] == placed[field]


async def test_boundaries_and_limits(
    client: AsyncClient, store: Store, staff: dict[str, str], settings: Settings
) -> None:
    db = store.session
    uid = verify_token(store.first["Authorization"].split()[1], settings)
    amount = Decimal("257000000000")
    ids = []
    products = list(
        await db.scalars(
            select(Product.id)
            .where(Product.restaurant_id == store.rid)
            .order_by(Product.id)
            .limit(6)
        )
    )
    assert len(products) == 6
    for index in range(108):
        rid = store.other if index == 107 else store.rid
        status = list(Status)[index] if index < 8 else Status.COMPLETED
        created = START - timedelta(seconds=1) if index == 8 else START
        oid = uuid4()
        if rid == store.rid and created == START:
            ids.append(oid)
        db.add(
            Order(
                id=oid,
                restaurant_id=rid,
                user_id=uid,
                idempotency_key=uuid4().hex,
                request_hash="a" * 64,
                status=status,
                fulfillment_type="DINE_IN",
                customer_name="Private",
                customer_phone="123",
                currency="RUB",
                subtotal=amount,
                total=amount,
                delivery_fee=0,
                created_at=created,
                updated_at=created,
                cancellation_deadline_at=created,
            )
        )
        await db.flush()
        if status == Status.COMPLETED:
            db.add(
                OrderStatusHistory(
                    restaurant_id=rid,
                    order_id=oid,
                    previous_status="READY",
                    new_status=status,
                    source="ADMIN",
                    created_at=START + timedelta(days=int(index == 9)),
                )
            )
        if rid == store.rid:
            db.add(
                OrderItem(
                    restaurant_id=rid,
                    order_id=oid,
                    position=0,
                    product_id=products[index % 6],
                    product_name="Same",
                    quantity=1000,
                    product_price=1000000,
                    modifiers_total=256000000,
                    unit_total=257000000,
                    item_total=amount,
                )
            )
    await db.commit()
    client.headers.update(staff)
    statements = []

    def capture(conn: object, cursor: object, sql: str, *args: object) -> None:
        if "WITH calendar AS" in sql or "WITH recent AS" in sql:
            statements.append(sql)

    engine = db.get_bind()
    event.listen(engine, "before_cursor_execute", capture)
    try:
        data = (await client.get(DAY)).json()
        live = (await client.get(LIVE)).json()
    finally:
        event.remove(engine, "before_cursor_execute", capture)
    assert len(statements) == 2
    summary = data["summary"]
    assert summary["created_count"] == sum(data["status_counts"].values()) == 106
    assert summary["completed_count"] == 99
    assert summary["average_check"] == "257000000000.00"
    await db.execute(text("SET LOCAL TIME ZONE 'America/New_York'"))
    result = await repository.period(
        db, store.rid, "Europe/Moscow", START, START + timedelta(days=1), [START]
    )
    assert result and result["amount"] == amount * 99
    assert result["series"][0]["created_count"] == 106
    assert summary["completed_amount"] == str(amount * 99)
    assert sum(int(p["completed_amount"]) for p in data["series"]) == amount * 99
    assert data["series"][0]["created_count"] == 106
    next_day = (await client.get(DAY.replace("2025-01-02", "2025-01-03"))).json()
    assert next_day["summary"]["completed_count"] == 1
    assert next_day["summary"]["created_count"] == 0
    assert all(p["created_count"] == 0 for p in data["series"][1:])
    leaders = data["top_products"]
    assert len({row["product_id"] for row in leaders}) == 5
    assert leaders == sorted(leaders, key=lambda row: (-row["units"], row["product_id"]))
    assert [row["id"] for row in live["recent_orders"]] == [
        str(oid) for oid in sorted(ids, reverse=True)[:5]
    ]
    assert live["active_count"] == 5
    assert (await client.get(ORDERS)).json()["total"] == 107
    active = ORDERS + "?active_only=true"
    page = (await client.get(active + "&fulfillment_type=DINE_IN&page_size=2")).json()
    assert page["total"] == 5 and len(page["items"]) == 2
    assert (await client.get(active + "&status=NEW")).status_code == 422
    assert (await client.get(ORDERS + "?active_only=false&status=NEW")).json()["total"] == 1


async def test_migration(store: Store) -> None:
    migration = import_module("migrations.versions.0009_analytics")

    def verify(connection: Connection) -> None:
        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()
            assert connection.scalar(text("SELECT timezone FROM restaurants")) == "Europe/Moscow"
            migration.downgrade()
            assert list(connection.execute(text("SELECT * FROM restaurants")).keys()) == ["id"]
            migration.upgrade()

    db = store.session
    try:
        await db.execute(text("CREATE TEMP TABLE restaurants (id int)"))
        await db.execute(text("SET LOCAL search_path TO pg_temp"))
        await db.execute(text("INSERT INTO restaurants VALUES (1)"))
        await db.execute(
            text("CREATE TEMP TABLE orders (id uuid, restaurant_id uuid, created_at timestamptz)")
        )
        await db.execute(
            text(
                "CREATE TEMP TABLE order_status_history (order_id uuid, restaurant_id uuid, "
                "created_at timestamptz, new_status text)"
            )
        )
        await (await db.connection()).run_sync(verify)
    finally:
        await db.rollback()
