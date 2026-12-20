import asyncio
from collections.abc import AsyncIterator, Callable
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import delete, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.db.session import get_session
from app.modules.restaurants.models import RestaurantSettings
from app.modules.restaurants.service import get_restaurant, initialize
from app.modules.users.models import Role, User
from app.modules.users.service import require_admin
from scripts.first_admin import promote

pytestmark = pytest.mark.integration
LOGIN = "/api/v1/auth/telegram"
ME = "/api/v1/users/me"


@pytest.fixture
async def isolated(client: AsyncClient, application: FastAPI) -> AsyncIterator[AsyncSession]:
    async with application.state.sessions() as base:
        assert await base.scalar(text("SELECT current_database()")) == "resto_service_test_db"
        connection = await base.connection()
        for table in ("users", "restaurants", "restaurant_settings"):
            await connection.execute(
                text(f"CREATE TEMP TABLE {table} (LIKE public.{table} INCLUDING ALL)")
            )
        async with AsyncSession(
            bind=connection, join_transaction_mode="create_savepoint", expire_on_commit=False
        ) as session:
            application.dependency_overrides[get_session] = lambda: session
            try:
                yield session
            finally:
                application.dependency_overrides.pop(get_session)
                await session.rollback()
        await base.rollback()


async def test_profile(
    client: AsyncClient, isolated: AsyncSession, signed: Callable[..., str]
) -> None:
    payload = {"initData": signed()}
    response = await client.post(LOGIN, json=payload)
    assert response.status_code == 200
    headers = {"Authorization": "Bearer " + response.json()["access_token"]}
    profile = (await client.get(ME, headers=headers)).json()
    assert profile["role"] == "CUSTOMER"
    user = (await isolated.scalars(select(User))).one()
    with pytest.raises(AppError):
        require_admin(user)
    await isolated.commit()
    for key in ["role", "telegram_id", "is_active", "first_name"]:
        body = {"phone": "+12025550123", key: "invalid"}
        assert (await client.patch(ME, headers=headers, json=body)).status_code == 422
    body = {"phone": "+1 202 555 0123"}
    assert (await client.patch(ME, headers=headers, json=body)).status_code == 200
    await promote(isolated, 1)
    with pytest.raises(SystemExit):
        await promote(isolated, 1)
    assert (await client.post(LOGIN, json={"initData": signed(name="Updated")})).status_code == 200
    updated = (await client.get(ME, headers=headers)).json()
    assert updated["id"] == profile["id"]
    assert updated["first_name"] == "Updated"
    assert updated["phone"] == "+12025550123"
    assert updated["role"] == "ADMIN"
    account = (await isolated.scalars(select(User))).one()
    assert require_admin(account).role == Role.ADMIN
    account.is_active = False
    await isolated.commit()
    assert (await client.get(ME, headers=headers)).status_code == 403
    await isolated.rollback()
    assert (await client.post(LOGIN, json=payload)).status_code == 403


async def test_concurrent_login(
    application: FastAPI, client: AsyncClient, signed: Callable[..., str]
) -> None:
    uid = uuid4().int % (2**52 - 1) + 1
    payload = {"initData": signed(uid)}
    async with application.state.sessions() as session:
        assert await session.scalar(text("SELECT current_database()")) == "resto_service_test_db"
        query = select(User).where(User.telegram_id == uid)
        assert await session.scalar(query) is None
        try:
            responses = await asyncio.gather(*(client.post(LOGIN, json=payload) for _ in range(3)))
            assert all(response.status_code == 200 for response in responses)
            assert (await session.scalars(query)).one().role == Role.CUSTOMER
        finally:
            await session.execute(delete(User).where(User.telegram_id == uid))
            await session.commit()


async def test_restaurant(client: AsyncClient, isolated: AsyncSession) -> None:
    await initialize(isolated)
    response = await client.get("/api/v1/restaurant")
    assert response.status_code == 200
    assert response.json()["settings"] == {
        "delivery_fee": "200",
        "minimum_delivery_order_amount": "1000",
        "cancellation_timeout_seconds": 300,
        "max_cart_items": 50,
        "max_cart_units": 100,
        "accepting_orders": False,
        "delivery_enabled": True,
        "dine_in_enabled": True,
    }
    restaurant = await get_restaurant(isolated)
    restaurant.settings.delivery_fee = Decimal(350)
    await isolated.commit()
    await initialize(isolated)
    isolated.expire_all()
    assert (await get_restaurant(isolated)).settings.delivery_fee == 350


@pytest.mark.parametrize("field", ["delivery_fee", "minimum_delivery_order_amount"])
async def test_fractional_price(isolated: AsyncSession, field: str) -> None:
    await initialize(isolated)
    settings = (await isolated.scalars(select(RestaurantSettings))).one()
    setattr(settings, field, Decimal("10.01"))
    with pytest.raises(IntegrityError):
        await isolated.flush()
    await isolated.rollback()
