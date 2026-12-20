import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import delete, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.core.config import Settings
from app.modules.admin_auth.models import AdminSession, AuthLimit, Credential
from app.modules.admin_auth.security import bucket, hasher
from app.modules.auth.service import issue_token, verify_token
from app.modules.cart import repository as cart_repo
from app.modules.cart.models import Cart
from app.modules.catalog.models import (
    Category,
    Modifier,
    ModifierGroup,
    Product,
    ProductModifierGroup,
)
from app.modules.catalog.service import menu
from app.modules.orders.models import Order, OrderItem, OrderItemModifier, OrderStatusHistory
from app.modules.restaurants import service as restaurant_service
from app.modules.restaurants.models import Restaurant, RestaurantSettings
from app.modules.users.models import Role, User
from scripts.seed_catalog import seed


@pytest.fixture
def settings() -> Settings:
    config = Settings(
        app_env="test",
        telegram_bot_token="synthetic-bot",
        jwt_secret_key="x" * 64,
        admin_jwt_secret_key="a" * 64,
        admin_rate_limit_key=uuid4().hex + uuid4().hex,
        admin_cookie_secure=False,
        admin_allowed_origins=["http://localhost:5173"],
        admin_login_pair_limit=5,
        admin_login_ip_limit=50,
        admin_login_user_limit=20,
        admin_access_ttl_minutes=15,
        admin_session_ttl_days=7,
        jwt_algorithm="HS256",
        telegram_init_data_max_age_seconds=300,
        jwt_access_token_expire_minutes=60,
    )
    config.connection_url()
    return config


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

        # Scope the shared lookup while keeping the real single-restaurant guard.
        async def scoped_restaurants(session: AsyncSession) -> list[Restaurant]:
            query = select(Restaurant).options(joinedload(Restaurant.settings))
            return list(await session.scalars(query.where(Restaurant.id == data.rid)))

        monkeypatch.setattr(
            cart_repo,
            "restaurant_ids",
            lambda: select(Restaurant.id).where(Restaurant.id == data.rid),
        )
        monkeypatch.setattr(restaurant_service, "find_restaurants", scoped_restaurants)
        client.headers.update(data.first)
        await db.commit()
        try:
            yield data
        finally:
            await db.rollback()
            for model in (
                OrderStatusHistory,
                OrderItemModifier,
                OrderItem,
                Order,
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
            await db.execute(delete(AdminSession).where(AdminSession.user_id.in_(users)))
            await db.execute(delete(Credential).where(Credential.user_id.in_(users)))
            await db.execute(delete(User).where(User.id.in_(users)))
            await db.commit()


ORIGIN = "http://localhost:5173"
AUTH = "/api/v1/admin/auth"


@pytest.fixture
async def operator(store: Store, settings: Settings) -> AsyncIterator[dict[str, str]]:
    uid = verify_token(store.second["Authorization"].split()[1], settings)
    login = uuid4().hex
    password = uuid4().hex
    encoded = await asyncio.to_thread(hasher.hash, password)
    db = store.session
    await db.execute(update(User).where(User.id == uid).values(role=Role.ADMIN))
    db.add(Credential(user_id=uid, login=login, password_hash=encoded))
    await db.commit()
    try:
        yield {"login": login, "password": password}
    finally:
        await db.rollback()
        keys = [
            ("ip", "127.0.0.1"),
            ("login", login),
            ("login", "unknown-" + login),
            ("pair", "127.0.0.1/" + login),
            ("pair", "127.0.0.1/unknown-" + login),
            ("refresh", "127.0.0.1"),
            ("change", str(uid)),
        ]
        hashes = [bucket(settings, scope, key) for scope, key in keys]
        await db.execute(delete(AuthLimit).where(AuthLimit.bucket_digest.in_(hashes)))
        await db.commit()


def csrf_headers(client: AsyncClient) -> dict[str, str]:
    return {"Origin": ORIGIN, "X-CSRF-Token": client.cookies["resto_admin_csrf_dev"]}


async def sign_in(client: AsyncClient, operator: dict[str, str]) -> None:
    assert (await client.get(AUTH + "/csrf")).status_code == 204
    result = await client.post(AUTH + "/login", headers=csrf_headers(client), json=operator)
    assert result.status_code == 200, result.status_code
    assert set(result.json()) == {"user", "access_expires_at", "session_expires_at"}


@pytest.fixture
async def staff(client: AsyncClient, operator: dict[str, str]) -> dict[str, str]:
    await sign_in(client, operator)
    headers = csrf_headers(client)
    headers["Authorization"] = ""
    headers["Cookie"] = "; ".join(f"{key}={value}" for key, value in client.cookies.items())
    client.cookies.clear()
    return headers
